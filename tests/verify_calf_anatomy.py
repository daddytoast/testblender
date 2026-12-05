"""Run in Blender with the saved V2.03 file. Write measured profiles, plots and metrics."""
from pathlib import Path
import sys
import csv
import json
import numpy as np
import bpy

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE),str(HERE.parent/"scripts")]
from calf_math import ROOT, Surface, angular, quads, segment_coefficients
from calf_anatomy import Anatomy, basis16, refine_eight
from test_calf_math import critical_points, turns
from verify_calf_reference import inspect_topology, coords, metrics, points

OUT = ROOT / "renders/V2_03"
PALETTE = {"B":"#707885","C":"#007f75","D":"#b65620"}


def measure_math(key,model):
    basis = angular if key=="B" else basis16
    theta = np.linspace(-2*np.pi,2*np.pi,521)
    for k in range(3):
        assert np.max(abs(basis(theta,k)-basis(theta+2*np.pi,k)))<1e-11
        assert np.max(abs(basis([-1e-10],k)-basis([1e-10],k)))<1e-7
    assert np.allclose(model.values(model.depth),model.data,rtol=0,atol=1e-10)
    circle = Surface("B") if key=="B" else Anatomy(key)
    constant = np.ones_like(circle.data)
    constant[:,:3] = [80*np.pi,0,0]
    circle.poly = segment_coefficients(circle.depth,constant,"B")
    assert np.max(abs(np.linalg.norm(circle.rings([0,105,250,350])[:,:,:2],axis=2)-40))<1e-10
    minimum = min(model.values(critical_points(model,c))[:,c].min() for c in range(3,model.data.shape[1]))
    assert minimum>0
    d = critical_points(model,0)
    p = model.values(d)[:,0]
    assert p.min()>0
    peak = d[p.argmax()]
    if key!="B":
        assert abs(peak-105)<1e-8 and abs(max(p)-360)<1e-8
        # The derivative is quadratic. Bound it on each interval, including
        # its vertex. A nonconstant cubic with these signs is strictly monotone.
        a,b,c,e = (arr[:,0] for arr in model.poly)
        for i,h in enumerate(np.diff(model.depth)):
            t = [0,h]
            if e[i] and 0 < -c[i]/(3*e[i]) < h:
                t.append(-c[i]/(3*e[i]))
            t=np.array(t)
            speeds=b[i]+2*c[i]*t+3*e[i]*t*t
            orientation = 1 if model.depth[i]<105 else -1
            assert np.min(orientation*speeds)>-1e-10 and np.max(orientation*speeds)>1e-5
    depth = np.arange(0,350.01,.25)
    rings = model.rings(depth,384)
    chord = np.linalg.norm(np.roll(rings,-1,axis=1)-rings,axis=2).sum(axis=1)
    error = np.max(abs(chord-model.values(depth)[:,0]))
    assert error<.05
    jumps=[]
    for z in model.depth[1:-1]:
        h=.01
        pts=model.rings(z+h*np.arange(-3,4))
        v=(pts[4]-pts[2])/(2*h)
        norm=np.linalg.norm(v,axis=1)
        v/=norm[:,None]
        acc=(2*pts[3]-5*pts[2]+4*pts[1]-pts[0]-(2*pts[3]-5*pts[4]+4*pts[5]-pts[6]))/h**2
        jumps.append(np.max(np.linalg.norm(acc-v*np.sum(acc*v,axis=1)[:,None],axis=1)/norm**2))
    assert max(jumps)<1e-7
    bounds=np.column_stack([rings[:,:,0].min(1),rings[:,:,0].max(1),rings[:,:,1].min(1),rings[:,:,1].max(1)])
    return dict(min_weight=minimum,peak=[peak,p.max()],chord_error=error,curvature_jump=max(jumps),
                turns_math=[depth[turns(col)].tolist() for col in bounds.T])


def refinement():
    old=Surface("B")
    new=Anatomy("C")
    new.data=np.column_stack((old.data[:,:3],refine_eight(old.data[:,3:])))
    new.poly=segment_coefficients(new.depth,new.data,"B")
    depth=np.arange(0,350.1,.5)
    error=np.max(np.linalg.norm(new.rings(depth,256)-old.rings(depth,256),axis=2))
    assert error<1e-9
    return error


def resolution(model,step,n):
    rings=model.grid(step,n)
    mesh=bpy.data.meshes.new("Временная проверка разрешения")
    mesh.from_pydata(rings.reshape(-1,3).tolist(),[],quads(*rings.shape[:2]))
    mesh.update()
    d,p,err=metrics(mesh,model)
    bpy.data.meshes.remove(mesh)
    return [step,n,err,d[p.argmax()],p.max()]


def chart(file,title,body,width,height):
    (OUT/file).write_text(f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}"><rect width="100%" height="100%" fill="white"/><g font-family="sans-serif" fill="#192932"><text x="20" y="26" font-size="18">{title}</text>'+''.join(body)+'</g></svg>',encoding='utf-8')


def plots(all_rings,depth):
    body=[]
    for i,z in enumerate([0,45,105,170,260,350]):
        x,y=125+(i%3)*240,150+(i//3)*240
        body.append(f'<path d="M{x-100} {y}h200 M{x} {y-105}v210" stroke="#ddd"/>')
        for key,rings in all_rings.items():
            shape=points(rings[np.searchsorted(depth,z),:,:2]*[1.4,-1.4]+[x,y])
            body.append(f'<polygon points="{shape}" fill="none" stroke="{PALETTE[key]}" stroke-width="1.8"/>')
        body.append(f'<text x="{x-38}" y="{y+115}">d = {z} мм</text>')
    legend='<text x="28" y="54" fill="#707885">B · исходная</text><text x="180" y="54" fill="#007f75">C · анатомическая</text><text x="395" y="54" fill="#b65620">D · стилизованная</text>'
    chart("BCD_sections.svg","Сечения сверху · +X вправо (наружу), +Y вверх (вперёд)",[legend]+body,735,515)
    for kind in ["silhouettes","curvature"]:
        body=[legend]
        for j,label in enumerate(["X min · медиально","X max · латерально","Y min · сзади","Y max · спереди"]):
            curves={}
            for key,rings in all_rings.items():
                axis=rings[:,:,j//2]
                y=axis.max(1) if j%2 else axis.min(1)
                if kind=="curvature":
                    slope=np.gradient(y,depth,edge_order=2)
                    y=np.gradient(slope,depth,edge_order=2)/(1+slope**2)**1.5
                curves[key]=y
            ymin=min(c.min() for c in curves.values())
            ymax=max(c.max() for c in curves.values())
            x=68+(j%2)*480
            top=99+(j//2)*236
            body.append(f'<text x="{x}" y="{top-12}">{label}</text>')
            for value in np.linspace(ymin,ymax,3):
                yy=top+151*(ymax-value)/(ymax-ymin)
                body.append(f'<path d="M{x} {yy}h380" stroke="#ddd"/><text x="{x-63}" y="{yy+4}" font-size="12">{value:.4f}</text>')
            for key,y in curves.items():
                pts=points(np.column_stack((x+380*depth/350,top+151*(ymax-y)/(ymax-ymin))))
                body.append(f'<polyline points="{pts}" fill="none" stroke="{PALETTE[key]}" stroke-width="1.8"/>')
            body.append(f'<text x="{x}" y="{top+172}">0</text><text x="{x+118}" y="{top+172}">Глубина, мм</text><text x="{x+350}" y="{top+172}">350</text>')
        title="Координаты четырёх границ, мм" if kind=="silhouettes" else "Знаковая кривизна четырёх границ сетки, 1/мм"
        chart("BCD_"+kind+".svg",title,body,960,530)


def verify():
    assert bpy.app.version==(5,1,2)
    units=bpy.context.scene.unit_settings
    assert units.system=="METRIC" and abs(1000*units.scale_length-1)<1e-6
    OUT.mkdir(exist_ok=True,parents=True)
    results={"refinement_mm":refinement()}
    all_rings={}
    with (OUT/"section_measurements.csv").open("w",newline="") as stream:
        writer=csv.writer(stream)
        writer.writerow(["variant","d_mm","perimeter_mm","width_mm","depth_AP_mm","W_over_AP",
                         "lateral_minus_medial_from_center_mm","posteromedial_minus_posterolateral_radius_mm",
                         "xmin_x","xmin_y","xmax_x","xmax_y","ymin_x","ymin_y","ymax_x","ymax_y"])
        for key in "BCD":
            model=Surface("B") if key=="B" else Anatomy(key)
            report=measure_math(key,model)
            obj=bpy.data.objects[key+" — правая голень"]
            assert obj.matrix_world.is_identity and not obj.modifiers
            mesh=obj.data
            inspect_topology(mesh)
            d,p,error=metrics(mesh,model)
            rings=coords(mesh).reshape(len(d),96,3)
            assert np.allclose(rings,model.grid(),atol=5e-6,rtol=0)
            all_rings[key]=rings
            peak=p.argmax()
            trials=[resolution(model,step,n) for step,n in [(2.5,192),(1.25,96),(1.25,192),(.625,192)]]
            assert trials[-1][2]<error
            if key!="B":
                assert np.all(np.diff(p[:peak+1])>0) and np.all(np.diff(p[peak:])<0)
                for loc,size in [(d[peak],p[peak])]+[(r[3],r[4]) for r in trials]:
                    assert abs(loc-105)<=1 and abs(size-360)<=.5
            assert abs(p[-1]-220)<=.5
            bounds=np.column_stack([rings[:,:,0].min(1),rings[:,:,0].max(1),rings[:,:,1].min(1),rings[:,:,1].max(1)])
            report.update(peak_mesh=[d[peak],p[peak]],lower=p[-1],error=error,trials=trials,
                          mesh_turns=[d[turns(y)].tolist() for y in bounds.T],sections=[])
            for i,(z,r) in enumerate(zip(d,rings)):
                xy=r[:,:2]
                center=model.values(z)[0,1:3]
                radii=np.linalg.norm(xy-center,axis=1)
                width,ap=np.ptp(xy,axis=0)
                extreme=xy[[xy[:,0].argmin(),xy[:,0].argmax(),xy[:,1].argmin(),xy[:,1].argmax()]]
                vals=[z,p[i],width,ap,width/ap,xy[:,0].max()+xy[:,0].min()-2*center[0],radii[60]-radii[84],*extreme.flatten()]
                writer.writerow([key]+[round(value,6) for value in vals])
                if z in model.depth:
                    report["sections"].append(np.round(vals[:7],3).tolist())
            results[key]=report
    plots(all_rings,d)
    (OUT/"measurements.json").write_text(json.dumps(results,indent=2)+"\n")
    print(json.dumps(results,ensure_ascii=False))


if __name__=="__main__":
    verify()
