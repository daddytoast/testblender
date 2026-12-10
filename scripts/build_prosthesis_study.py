"""Standalone V2.09 diagnostic scene and vector plates."""
from pathlib import Path
import sys
import json
import numpy as np
import bpy
from mathutils import Vector
sys.path.insert(0,str(Path(__file__).resolve().parent))
from calf_shell import build,mesh_obj
from prosthesis_axis import Axis,Space,section,unit

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/"renders/V2_09"
FILE=ROOT/"builds/V2_09_prosthesis_study.blend"


def actual(obj,module_to_world=None,mm_per_unit=None):
    """Rigid module pose in Blender units; object transform may include scale."""
    world=np.array(obj.matrix_world,dtype=float)
    if module_to_world is None:
        u,s,vt=np.linalg.svd(world[:3,:3])
        if s.min()<=0:raise ValueError("Нулевой масштаб")
        if np.linalg.det(u@vt)<0:u[:,-1]*=-1
        module_to_world=np.eye(4)
        module_to_world[:3,:3]=u@vt
        module_to_world[:3,3]=world[:3,3]
    pose=np.asarray(module_to_world)
    rotation=pose[:3,:3]
    if not np.allclose(rotation.T@rotation,np.eye(3)) or np.linalg.det(rotation)<0:
        raise ValueError("Базис модуля должен быть правым и ортонормированным.")
    local=np.linalg.solve(pose,world)
    if abs(np.linalg.det(local[:3,:3]))<1e-14:raise ValueError("Вырожденное преобразование.")
    if mm_per_unit is None:
        units=bpy.context.scene.unit_settings
        mm_per_unit=1000*(units.scale_length if units.system!="NONE" else 1)
    if not np.isfinite(mm_per_unit) or mm_per_unit<=0:raise ValueError("Неверные единицы.")
    mesh=obj.data
    mesh.calc_loop_triangles()
    faces=np.array([t.vertices[:] for t in mesh.loop_triangles])
    reg=mesh.attributes["shell_region"]
    region=[reg.data[t.polygon_index].value for t in mesh.loop_triangles]
    xyz=(np.array([v.co[:] for v in mesh.vertices])@local[:3,:3].T+local[:3,3])*mm_per_unit
    if np.linalg.det(local[:3,:3])<0:faces=faces[:,::-1]
    return Space(xyz,faces,region)


def tube_mesh(axis,n=128):
    v,f=axis.mesh(n)
    tris=[(q[0],q[i],q[i+1]) for q in f for i in range(1,len(q)-1)]
    return v,np.array(tris)


def poly(pts,color,fill="none",opacity=1,width=1):
    xy=" ".join(f"{x:.2f},{y:.2f}" for x,y in pts)
    return f'<polyline points="{xy}" stroke="{color}" fill="{fill}" opacity="{opacity}" stroke-width="{width}"/>'


def text(x,y,s):
    return f'<text x="{x}" y="{y}" font-family="sans-serif" font-size="15">{s}</text>'


def svg(name,w,h,body):
    (OUT/name).write_text(f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}"><rect width="100%" height="100%" fill="white"/>'+''.join(body)+'</svg>',encoding="utf-8")


def views(outer,axis):
    body=[]
    for i,(horizontal,vertical,label) in enumerate([
        (unit([1,-1,0]),unit([.14,.14,.98]),"Три четверти"),([1,0,0],[0,0,1],"Спереди"),([0,1,0],[0,0,1],"Сбоку")]):
        def project(p):
            return np.stack([100+200*i+p@horizontal,55-p@vertical],axis=-1)
        p=project(outer)
        def outline(p):
            idx=np.arange(len(p))
            a=p[idx,p[:,:,0].argmin(1)]
            b=p[idx,p[:,:,0].argmax(1)]
            return np.vstack([a,b[::-1],a[:1]])
        body.append(poly(outline(p),"#48798a","#84bed0",.55))
        for ring in p[::12]:body.append(poly(ring,"#6393a2",opacity=.4))
        v,_=axis.mesh(128)
        body.append(poly(outline(project(v.reshape(2,-1,3))),"#a64b1d","#e69b63",.85))
        for ring in project(v.reshape(2,-1,3)):body.append(poly(ring,"#a64b1d"))
        body.append(text(20+200*i,20,label))
    svg("views.svg",600,435,body)


def cuts(space,axes):
    axis=axes[0]
    v,f=tube_mesh(axis)
    body=[]
    for col,normal in enumerate(([0,0,1],axis.w)):
        body.append(text(8+col*200,20,["Горизонтальные","Поперёк оси"][col]))
        for row,d in enumerate((55,150,290)):
            p=axis.point((d+axis.top[2])/-axis.w[2])
            basis=np.eye(3)[:2] if col==0 else axis.frame[:2]
            for tris,color in ((space.inner,"#36677a"),(v[f],"#bd5c21")):
                segments=section(tris,p,normal)
                for seg in segments:
                    body.append(poly((seg-p)@basis.T*[1,-1]+[90+col*200,95+row*147],color))
            body.append(text(10+col*200,157+row*147,f"d = {d} мм"))
    svg("sections.svg",400,463,body)
    body=[]
    for col,ax in enumerate(axes):
        v,f=tube_mesh(ax)
        normal=unit(np.cross(ax.w,[1,0,0]))
        h=unit(np.cross(normal,ax.w))
        for tris,color in ((space.tri,"#537d88"),(v[f],"#c45923")):
            for seg in section(tris,ax.top,normal):
                body.append(poly(np.column_stack(((seg-ax.top)@h, (seg-ax.top)@ax.w))+[108+210*col,57],color))
        body.append(text(10+col*210,20,["Рабочий пример","Недостаточный зазор","Пересечение"][col]))
    svg("longitudinal.svg",630,435,body)


def heatmap(space,axis):
    body=[text(12,21,"Направленный зазор от трубки, мм · угол вокруг оси")]
    rows=["s_mm,angle_deg,gap_mm,x_mm,y_mm,z_mm,nx,ny,nz"]
    for i,s in enumerate(np.linspace(0,axis.length,51)):
        for j in range(72):
            hit=space.directed(axis,s,np.deg2rad(5*j))
            val=hit[0] if hit else None
            rows.append(",".join(str(round(float(x),6)) for x in [s,5*j,*hit[:1],*hit[1],*hit[2]]) if hit else f"{s},{5*j},,,,,,,")
            color="#888" if val is None else "#af3d32" if val<2 else "#cf9862" if val<15 else "#8dbfc2" if val<30 else "#376779"
            body.append(f'<rect x="{65+6*j}" y="{45+6*i}" width="6" height="6" fill="{color}"/>')
    for j in (0,90,180,270):body.append(text(65+int(j*1.2),40,str(j)+"°"))
    for i in (0,25,50):body.append(text(4,55+i*6,f"{axis.length*i/50:.0f}"))
    body.append(text(5,378,"s, мм · красный &lt;2 · охра 2–15 · светлый 15–30 · тёмный ≥30"))
    svg("clearance_map.svg",520,395,body)
    (OUT/"directional.csv").write_text("\n".join(rows)+"\n")


def main():
    OUT.mkdir(exist_ok=True)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene=bpy.context.scene
    scene.unit_settings.system="METRIC"
    scene.unit_settings.scale_length=.001
    scene.unit_settings.length_unit="MILLIMETERS"
    outer,inner,source=build("reference",3)
    shell=mesh_obj("Оболочка · C · 3 мм",outer,inner,source,"normal_plane",3,"reference")
    scene.collection.objects.link(shell)
    shell.display_type="WIRE"
    space=actual(shell)
    def config(x,ax=0,ay=0):
        return Axis.from_fields(30,x,0,ax,ay,20,330)
    low,high=0,40
    for _ in range(12):
        mid=(low+high)/2
        if space.analyze(config(mid))["upper_mm"]>1:low=mid
        else:high=mid
    axes=[Axis.from_fields(30,-5,5,1,-1,20,330),config(high),config(20,5,0)]
    for i,axis in enumerate(axes):
        verts,faces=axis.mesh(128)
        mesh=bpy.data.meshes.new("Габарит цилиндра")
        mesh.from_pydata(verts.tolist(),[],faces)
        obj=bpy.data.objects.new(["Трубка · основной вид","Трубка · малый зазор","Трубка · конфликт"][i],mesh)
        col=bpy.data.collections.new(obj.name)
        scene.collection.children.link(col)
        col.objects.link(obj)
        obj.color=(.9,.35,.08,1)
        obj["diagnostic_only"]=True
        obj["axis_fields"]=axis.fields()
        col.hide_viewport=col.hide_render=bool(i)
    for area in bpy.context.screen.areas:
        if area.type=="VIEW_3D":
            sp=area.spaces.active
            sp.clip_end=4000
            sp.region_3d.view_distance=565
            sp.region_3d.view_location=(0,0,-175)
            sp.region_3d.view_rotation=Vector((-1,-1,-.2)).to_track_quat("-Z","Y")
            sp.overlay.show_overlays=False
            sp.shading.color_type="OBJECT"
    bpy.context.preferences.filepaths.save_version=0
    bpy.ops.wm.save_as_mainfile(filepath=str(FILE))
    views(outer,axes[0]); cuts(space,axes); heatmap(space,axes[0])
    (OUT/"examples.json").write_text(json.dumps([dict(fields=a.fields(),**space.analyze(a)) for a in axes],indent=2))


if __name__=="__main__":main()
