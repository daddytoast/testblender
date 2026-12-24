"""One pose rig per control chain. Synchronize only after a modal operation ends."""
import json
import math
import sys
import bpy
from mathutils import Matrix

api = sys.modules[__package__]
LOW = "01 · Нижняя пирамида XY"
LENGTH = "02 · Длина трубки Y"
SEAT = "03 · Втулка Z"
HIGH = "04 · Верхняя пирамида XY"
LOCK = "05 · Замок Z"
NAMES = (LOW,LENGTH,SEAT,HIGH,LOCK)
KEY = "nakladka_d92_control"
BUSY = set()


def owners(p):
    return [r.uid for r in p.rows]


def straight(p):
    if len(p.rows)!=4:
        return None
    r=p.rows[2]
    # The upper run must be one unambiguous cylinder before the receiver.
    if (r.profiled and len(r.zones)==3 and
            [z.shape for z in r.zones]==["CYL","TAPER","CYL"] and
            r.zones[1].top==r.zones[0].top and r.zones[1].bottom==r.zones[2].top
            and r.zones[0].top<r.zones[2].top):
        return r.zones[0]
    return None


def supported(p):
    return ([r.role for r in p.rows]==["lock","collar","receiver","base"]
        and [r.kind for r in p.rows]==["adapter","sleeve","tube","adapter"]
        and p.rows[0].mode in ("auto","pyramid")
        and p.rows[1].mode=="seat" and p.rows[2].mode=="pyramid")


def channels(rig):
    return {name:[*b.location,*b.rotation_euler,*b.scale] for name in NAMES
            for b in [rig.pose.bones[name]]}


def changed(p):
    if not p.rig_id:
        return False
    r=p.controller
    try:
        return (not r or r.get(KEY)!=p.rig_id or r.mode=='EDIT'
                or channels(r)!=json.loads(r["channels"]))
    except (KeyError,ValueError,TypeError):
        return True


def reset(rig,values):
    for name,v in values.items():
        b=rig.pose.bones[name]
        b.location=v[:3]
        b.rotation_euler=v[3:6]
        b.scale=v[6:]


def write(scene,rig,objects):
    p=scene.nakladka_d92
    lock,seat,tube,base=p.rows
    scale=api.scale_mm(scene)
    heights=[api.dimensions(api.zone_values(row))[1] for row in p.rows]
    zone=straight(p)
    length=zone.length if zone else heights[2]
    rig.matrix_world=objects[base.uid].matrix_basis.copy()
    bones=rig.pose.bones
    for name in NAMES:
        b=bones[name]
        b.rotation_mode="XYZ"
        b.rotation_euler=(0,0,0)
        b.scale=(1,1,1)
        b.location=(0,0,0)
        b.lock_location=(True,)*3
        b.lock_rotation=(True,)*3
        b.lock_scale=(True,)*3
    lower=bones[LOW]
    lower.location.z=heights[3]/scale
    lower.lock_rotation=(False,False,True)
    lower.rotation_euler=(-math.radians(tube.beta),math.radians(tube.alpha),0)
    stretch=bones[LENGTH]
    stretch.location.y=(heights[2]-length)/scale
    stretch.lock_scale=(True,zone is None,True)
    stretch.scale.y=length/(stretch.bone.length*scale)
    bones[SEAT].location.z=heights[2]/scale
    bones[HIGH].location.z=heights[1]/scale
    for name,row in ((SEAT,seat),(LOCK,lock)):
        bones[name].lock_rotation=(True,True,False)
        bones[name].rotation_euler.z=math.radians(row.twist)
    high=bones[HIGH]
    if lock.mode=="auto":
        local=lower.rotation_euler.to_matrix() @ bones[SEAT].rotation_euler.to_matrix()
        high.rotation_euler=Matrix(api.geometry.align(local)).to_euler("XYZ")
    else:
        high.lock_rotation=(False,False,True)
        high.rotation_euler=(-math.radians(lock.beta),math.radians(lock.alpha),0)
    rig["channels"]=json.dumps(channels(rig))


def disable(scene):
    p=scene.nakladka_d92
    r=p.controller
    if r and r.get(KEY)==p.rig_id and r.type=="ARMATURE" and tuple(r.users_scene)==(scene,):
        if r.mode!='OBJECT':
            raise ValueError("Перейдите в объектный режим")
        if r.children or len(r.users_collection)!=1:
            raise ValueError("Проверьте связи арматуры")
        data=r.data
        bpy.data.objects.remove(r,do_unlink=True)
        if not data.users:
            bpy.data.armatures.remove(data)
    p.controller=None
    p.rig_id=""
    p.sync_note=""


def enable(context):
    scene=context.scene
    p=scene.nakladka_d92
    state=json.loads(p.applied or "{}")
    if p.rig_id or not supported(p) or api.current_bands(scene,state)[0] is None:
        raise ValueError("Создайте актуальную контрольную сборку из четырёх деталей")
    objects=api.owned(scene,state)
    data=bpy.data.armatures.new("Управление голенью")
    r=bpy.data.objects.new("Управление голенью",data)
    scene.collection.objects.link(r)
    p.controller=r
    p.rig_id=api.uuid4().hex
    r[KEY]=p.rig_id
    r["owners"]=json.dumps(owners(p))
    r.show_in_front=True
    data.show_names=True
    data.display_type="OCTAHEDRAL"
    r.lock_location=r.lock_rotation=r.lock_scale=(True,)*3
    try:
        for obj in context.selected_objects:
            obj.select_set(False)
        context.view_layer.objects.active=r
        r.select_set(True)
        bpy.ops.object.mode_set(mode="EDIT")
        for name,parent,size,owner in ((LOW,None,42,2),(LENGTH,LOW,120,2),(SEAT,LOW,38,1),
                                        (HIGH,SEAT,50,0),(LOCK,HIGH,34,0)):
            bone=data.edit_bones.new(name)
            n=size/api.scale_mm(scene)
            bone.head=(0,0,0)
            bone.tail=(0,0,n) if name==LENGTH else (0,-n if name==LOCK else n,0)
            if name==LOCK:
                # Keep the local Z rotation axis aligned with the lock.
                bone.align_roll((0,0,1))
            if parent:
                bone.parent=data.edit_bones[parent]
            bone[KEY]=p.rows[owner].uid
        bpy.ops.object.mode_set(mode="OBJECT")
        write(scene,r,objects)
    except Exception:
        if r.mode!='OBJECT':
            bpy.ops.object.mode_set(mode="OBJECT")
        disable(scene)
        raise


def read(p,rig,old,new):
    lock,seat,tube,_=p.rows
    edits=[]
    for name in NAMES:
        before,after=old[name],new[name]
        if before==after:
            continue
        bone=rig.pose.bones[name]
        locks=(*bone.lock_location,*bone.lock_rotation,*bone.lock_scale)
        if any(not math.isfinite(y) or (blocked and x!=y) for x,y,blocked in zip(before,after,locks)):
            raise ValueError("Недопустимое движение контроллера")
        if name in (LOW,HIGH):
            if name==HIGH and lock.mode!="pyramid":
                raise ValueError("Сначала выберите ручной режим замка")
            row=tube if name==LOW else lock
            edits.extend([(row,"alpha",math.degrees(after[4])),(row,"beta",-math.degrees(after[3]))])
        elif name==LENGTH:
            zone=straight(p)
            if zone is None or after[7]<=0:
                raise ValueError("Нужна однозначная прямая зона и положительная длина")
            edits.append((zone,"length",zone.length*after[7]/before[7]))
        else:
            angle=math.degrees(after[5])%360
            if name==LOCK:
                angle=(math.floor(angle/90+.5)%4)*90
            edits.append((lock if name==LOCK else seat,"twist",angle))
    return edits


def sync(scene,modal=False):
    """The timer only consumes committed changes. Never infer input from meshes."""
    p=scene.nakladka_d92
    if _paused or not p.rig_id or modal or scene.session_uid in BUSY:
        return
    BUSY.add(scene.session_uid)
    rig=p.controller
    previous=None
    rollback=[]
    try:
        if not rig or rig.get(KEY)!=p.rig_id or rig.type!="ARMATURE" or rig.name not in scene.objects:
            raise ValueError("Нет привязанной арматуры")
        if rig.mode=="EDIT":
            return
        if rig.parent or rig.constraints or rig.animation_data or any(
                b.constraints or b.rotation_mode!="XYZ" for b in rig.pose.bones):
            raise ValueError("Уберите внешнее управление арматурой")
        previous=json.loads(rig["channels"])
        now=channels(rig)
        state=json.loads(p.applied)
        moves=previous!=now
        if not supported(p) or owners(p)!=json.loads(rig["owners"]):
            raise ValueError("Состав изменён · отключите арматуру для ручной работы")
        for name,index in zip(NAMES,(2,2,1,0,0)):
            if rig.data.bones[name].get(KEY)!=p.rows[index].uid:
                raise ValueError("Нарушена привязка контроллера")
        pending=api.pending(p,state,api.scale_mm(scene))
        if moves and pending:
            raise ValueError("Конфликт · черновик сохранён, движение отменено")
        if not moves and not pending:
            if p.sync_note and not changed(p):
                p.sync_note=""
            return
        objects=api.owned(scene,state)
        if any(api.mesh_stamp(o.data)!=state["meshStamps"][uid] or
               api.matrix_values(o)!=state["placement"][uid] for uid,o in objects.items()):
            raise ValueError("Изменены меши или поза · проверьте сборку вручную")
        edits=read(p,rig,previous,now)
        if not moves and p.rows[0].mode=="auto" and state["joints"][0][2]=="pyramid":
            edits=[(p.rows[0],"alpha",0),(p.rows[0],"beta",0)]
        rollback=[(row,key,getattr(row,key)) for row,key,value in edits]
        for row,key,value in edits:
            setattr(row,key,value)
        write(scene,rig,objects)
        api.apply(scene,state,objects)
        api._choices.pop(scene.session_uid,None)
        p.sync_note=""
    except Exception as exc:
        for row,key,value in rollback:
            setattr(row,key,value)
        if previous is not None and all(n in rig.pose.bones for n in NAMES):
            reset(rig,previous)
            rig["channels"]=json.dumps(previous)
        if p.sync_note!=str(exc):
            p.sync_note=str(exc)
    finally:
        BUSY.discard(scene.session_uid)


import time
_fault=""
_heartbeat=0.
_active=set()
_pause_time=0.


def ensure_timer():
    if hasattr(bpy.types.Scene,"nakladka_d92") and not bpy.app.timers.is_registered(tick):
        bpy.app.timers.register(tick,first_interval=.1,persistent=True)


@bpy.app.handlers.persistent
def watch(scene,*args):
    # Only schedule work here. No writes to evaluated data.
    if not _paused and getattr(getattr(scene,"nakladka_d92",None),"rig_id",""):
        ensure_timer()


def moving(w):
    for op in getattr(w,"modal_operators",()):
        label=getattr(op,"bl_idname","") or ""
        if label.upper().startswith(("TRANSFORM_OT_","TRANSFORM.")):
            return True
    return False


def tick():
    global _heartbeat,_fault
    if not hasattr(bpy.types.Scene,"nakladka_d92"):
        return None
    try:
        # Blender executes timers on the main thread between operations.
        if _paused:
            if time.monotonic()-_pause_time<1:
                return .15
            resume()
        if bpy.app.is_job_running("RENDER"):
            return .25
        windows=[w for wm in bpy.data.window_managers for w in wm.windows]
        scenes={w.scene.session_uid:w.scene for w in windows if w.scene}
        if not scenes and bpy.context.scene:
            scenes[bpy.context.scene.session_uid]=bpy.context.scene
        _active.clear()
        for uid,scene in scenes.items():
            if not scene.nakladka_d92.rig_id or not scene.is_editable:
                continue
            if any(moving(w) for w in windows if w.scene==scene):
                _active.add(uid)
                continue
            sync(scene)
        _heartbeat=time.monotonic()
        _fault=""
    except Exception as exc:
        message=type(exc).__name__+" "+str(exc)
        if _fault!=message:
            import traceback
            traceback.print_exc()
        _fault=message
    return .15


class NAKD92_OT_reconnect(bpy.types.Operator):
    bl_idname="nakd92.reconnect"
    bl_label="Синхронизировать позу"
    bl_description="Перезапустить обновление и обработать текущую позу по обычным правилам"
    bl_options={'UNDO'}

    def execute(self,context):
        global _fault
        if bpy.app.is_job_running("RENDER"):
            return {'CANCELLED'}
        resume()
        ensure_timer()
        _fault=""
        sync(context.scene)
        p=context.scene.nakladka_d92
        if p.sync_note or changed(p):
            self.report({'WARNING'},p.sync_note or "Проверьте привязку арматуры")
        else:
            self.report({'INFO'},"Поза синхронизирована")
        return {'FINISHED'}


class NAKD92_OT_rig(bpy.types.Operator):
    bl_idname="nakd92.rig"
    bl_label="Арматура голени"
    bl_options={'UNDO'}

    @classmethod
    def poll(cls,context):
        return context.mode=="OBJECT" and context.scene.is_editable

    def execute(self,context):
        try:
            if context.scene.nakladka_d92.rig_id:
                disable(context.scene)
            else:
                enable(context)
            return {'FINISHED'}
        except (ValueError,RuntimeError,KeyError) as exc:
            self.report({'ERROR'},str(exc))
            return {'CANCELLED'}


def draw(layout,p):
    if not p.rig_id and not supported(p):
        return
    box=layout.box()
    box.operator("nakd92.rig",text="Отключить арматуру" if p.rig_id else "Включить арматуру")
    if p.rig_id:
        import textwrap
        if _fault:
            for line in textwrap.wrap(_fault,24):
                box.label(text=line,icon='ERROR')
        if not bpy.app.timers.is_registered(tick) or time.monotonic()-_heartbeat>2:
            status="Нет обновления"
        elif bpy.context.scene.session_uid in _active:
            status="Идёт движение"
        elif p.sync_note:
            status="Проверьте параметры"
        elif changed(p):
            status="Поза ожидает применения"
        else:
            status="Автообновление активно"
        box.label(text=status)
        box.operator("nakd92.reconnect")
        box.label(text="Pose Mode · локальные оси")
        box.label(text="Для отключения · Object Mode")
        if not straight(p):
            box.label(text="Длина заблокирована · уточните прямую зону")
        if p.sync_note:
            import textwrap
            box.label(text="Изменение отклонено",icon="ERROR")
            width=max(13,int((bpy.context.region.width-65)/(8*bpy.context.preferences.system.ui_scale)))
            for line in textwrap.wrap(p.sync_note,width):
                box.label(text=line)
        for line in active_lines():
            box.label(text=line)

# These readouts are read-only, including during modal transforms.
def readout(p, name):
    r=p.controller
    b=r.pose.bones[name]
    if name==LENGTH:
        zone=straight(p)
        if zone is None:
            return ["Длина заблокирована"]
        old=json.loads(r["channels"])[name][7]
        mm=zone.length*b.scale.y/old
        if not math.isfinite(mm) or mm<=0:
            return ["Нужна длина больше нуля"]
        total=api.dimensions(api.zone_values(p.rows[2]))[1]+mm-zone.length
        return [f"Трубка  {mm:.2f} мм",f"Изменение  {mm-zone.length:+.2f} мм",
                f"С адаптером  {total:.2f} мм"]
    x,y,z=map(math.degrees,b.rotation_euler)
    if name in (LOW,HIGH):
        label="Нижний стык" if name==LOW else "Верхний стык"
        if name==HIGH and p.rows[0].mode=="auto":
            label+=" · авто"
        return [label,f"X  {y:+.2f}°    Y  {-x:+.2f}°"]
    if name==LOCK:
        return [f"Замок  {z%360:.1f}°",f"Фиксация  {math.floor(z/90+.5)%4*90}°"]
    return [f"Втулка  {z%360:.2f}°"]


def active_lines():
    ctx=bpy.context
    if not ctx.scene:
        return ()
    p=ctx.scene.nakladka_d92
    if not p.rig_id or not p.controller or p.controller.mode!="POSE" or not supported(p):
        return ()
    bone=p.controller.data.bones.active
    if not bone or bone.name not in NAMES:
        return ()
    try:
        return readout(p,bone.name)
    except (ValueError,KeyError,IndexError,ZeroDivisionError,ReferenceError,TypeError):
        return ()


def hud():
    import blf
    lines=active_lines()
    if not lines:
        return
    font=0
    size=round(16*bpy.context.preferences.system.ui_scale)
    blf.size(font,size)
    blf.enable(font,blf.SHADOW)
    try:
        blf.shadow(font,5,0,0,0,1)
        for i,line in enumerate(lines):
            blf.color(font,1,.85,.35,1) if not i else blf.color(font,1,1,1,1)
            blf.position(font,24,55+(len(lines)-1-i)*(size+8),0)
            blf.draw(font,line)
    finally:
        blf.disable(font,blf.SHADOW)
        blf.color(font,1,1,1,1)


_paused=False
_hud=None

@bpy.app.handlers.persistent
def pause(*args):
    global _paused,_pause_time
    _pause_time=time.monotonic()
    _paused=True

@bpy.app.handlers.persistent
def resume(*args):
    global _paused
    _paused=False
    ensure_timer()

def hooks(enable):
    global _hud
    h=bpy.app.handlers
    for handlers,fn in ((h.depsgraph_update_post,watch),(h.undo_pre,pause),(h.redo_pre,pause),(h.undo_post,resume),
                        (h.redo_post,resume),(h.load_post,resume)):
        if enable and fn not in handlers:
            handlers.append(fn)
        elif not enable and fn in handlers:
            handlers.remove(fn)
    if enable and _hud is None:
        _hud=bpy.types.SpaceView3D.draw_handler_add(hud,(),'WINDOW','POST_PIXEL')
    elif not enable and _hud is not None:
        bpy.types.SpaceView3D.draw_handler_remove(_hud,'WINDOW')
        _hud=None
    if enable:
        resume()
