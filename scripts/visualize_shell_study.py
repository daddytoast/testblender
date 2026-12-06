"""Non-destructive plates. Run with the saved study open. No save of modified scene."""
from html import escape
import sys
from pathlib import Path
from mathutils import Vector
sys.path.insert(0,str(Path(__file__).resolve().parent))
from build_shell_study import *


def svg(name,w,h,body):
    (OUT/name).write_text(f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}"><rect width="100%" height="100%" fill="white"/><g font-family="sans-serif" fill="#192a36">'+''.join(body)+'</g></svg>',encoding='utf-8')


def label(x,y,t):
    return f'<text x="{x}" y="{y}" font-size="15">{escape(t)}</text>'


def cut(mesh,axis,value):
    mesh.calc_loop_triangles()
    x=np.array([v.co[:] for v in mesh.vertices])
    tri=x[np.array([f.vertices[:] for f in mesh.loop_triangles])]
    signed=tri[:,:,axis]-value
    mask=(signed.min(1)<0)&(signed.max(1)>0)
    tri,signed=tri[mask],signed[mask]
    segments=[]
    for face,delta in zip(tri,signed):
        pts=[]
        for i,j in [(0,1),(1,2),(2,0)]:
            if delta[i]*delta[j]<0:
                pts.append(face[i]+delta[i]/(delta[i]-delta[j])*(face[j]-face[i]))
        if len(pts)==2:segments.append(pts)
    return np.array(segments)


def diagrams(objs):
    modes=list(objs)
    colors=["#9e5630","#287293","#46845c","#743c82"]
    longitudinal=[label(15,24,"Продольное сечение X = 0,13 мм · одинаковый масштаб")]
    cross=[label(15,24,"Поперечные сечения · +Y вверх, +X вправо · единый масштаб")]
    maps=[label(15,24,"Ошибка ближайшей толщины (мм) · развёртка по азимуту вокруг оси Z")]
    ends=[label(15,24,"Смещение внутренней границы по Z (мм) против углового индекса от 0 до 360°")]
    for col,(mode,obj) in enumerate(objs.items()):
        title={"normal_plane":"Нормали · плоскость","normal_raw":"Нормали · естественный","radial":"Радиальный","solid_complex":"Solidify · Complex"}[mode]
        ox=col*248
        for items in (longitudinal,cross,maps,ends):
            items.append(label(ox+20,50,title))
        def lines(items,seg):
            path=' '.join(f'M{a:.2f} {b:.2f}L{c:.2f} {d:.2f}' for ((a,b),(c,d)) in seg)
            items.append(f'<path d="{path}" fill="none" stroke="{colors[col]}" stroke-width="1.2"/>')
        sec=cut(obj.data,0,.13)
        lines(longitudinal,sec[:,:,[1,2]]*[1.45,-1.45]+[ox+124,70])
        for i,d in enumerate([.13,105.13,260.13,349.87]):
            sec=cut(obj.data,2,-d)
            lines(cross,sec[:,:,:2]*[1.23,-1.23]+[ox+124,145+i*185])
            cross.append(label(ox+18,238+i*185,f'{d:g} мм'))
        a=np.loadtxt(OUT/f"{mode}_map.csv",delimiter=",",comments="#")
        for x,y,z,error,body in a:
            xx=ox+12+(np.arctan2(y,x)%(2*np.pi))/(2*np.pi)*215
            color="#2a638d" if error<-.1 else "#82bad1" if error<-.01 else "#b9d1b3" if error<=.01 else "#e2a261" if error<=.1 else "#b04633"
            maps.append(f'<circle cx="{xx:.1f}" cy="{70-z:.1f}" r="2" fill="{color}"/>')
        xyz=np.array([v.co[:] for v in obj.data.vertices]).reshape(2,-1,96,3)
        ends.append(f'<path d="M{ox+12} 152h216" stroke="gray"/>')
        for idx,c in [(0,"#246897"),(-1,"#b35423")]:
            dz=xyz[1,idx,:,2]-xyz[0,idx,:,2]
            pts=' '.join(f'{ox+12+i*216/96:.1f},{152-v*100:.1f}' for i,v in enumerate(np.r_[dz,dz[0]]))
            ends.append(f'<polyline points="{pts}" fill="none" stroke="{c}" stroke-width="2"/>')
    maps.append(label(12,451,"По высоте: 0 мм сверху, 350 мм снизу. Синий < −0,10; голубой < −0,01; зелёный ±0,01; охра до +0,10; красный выше."))
    ends.append(label(12,282,"Синий — верх; оранжевый — низ. Горизонталь — ноль; 100 пикселей = 1 мм по Z."))
    svg("longitudinal.svg",992,605,longitudinal)
    svg("sections.svg",992,817,cross)
    svg("thickness_map.svg",992,477,maps)
    svg("ends.svg",992,310,ends)


def main():
    s=bpy.context.scene
    objs={mode:next(o for o in s.objects if o["case"]=="reference" and o["method"]==mode)
          for mode in ("radial","solid_complex","normal_raw","normal_plane")}
    diagrams(objs)
    s.render.engine="CYCLES"
    s.cycles.samples=6
    s.cycles.use_denoising=True
    s.world=bpy.data.worlds.new("Студия")
    s.world.color=(.32,)*3
    camera=bpy.data.objects.new("Вид",bpy.data.cameras.new("Ортография"))
    s.collection.objects.link(camera)
    camera.data.type="ORTHO"
    camera.data.clip_end=2000
    s.camera=camera
    sun=bpy.data.objects.new("Свет",bpy.data.lights.new("Свет","SUN"))
    s.collection.objects.link(sun)
    sun.data.energy=2.4
    s.render.resolution_percentage=100
    s.render.resolution_x=960
    for name,obj in objs.items():
        col=obj.users_collection[0]
        col.hide_render=col.hide_viewport=False
    for view,vec in [("overview",(1,1,.4)),("top",(0,0,1)),("bottom",(0,0,-1))]:
        rot=(-Vector(vec)).to_track_quat("-Z","Y")
        right=rot@Vector((1,0,0))
        for i,obj in enumerate(objs.values()):
            obj.location=(i-1.5)*155*right
        target=Vector((0,0,-175))
        camera.location=target+Vector(vec).normalized()*800
        camera.rotation_euler=rot.to_euler()
        camera.data.ortho_scale=620
        sun.rotation_euler=(-(rot@Vector((-.5,.65,1)))).to_track_quat("-Z","Y").to_euler()
        s.render.resolution_y=635 if view=="overview" else 260
        s.render.filepath=str(OUT/(view+".png"))
        bpy.ops.render.render(write_still=True)


if __name__=="__main__":
    main()
