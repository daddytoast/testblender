"""Geometry, extrapolation trials, continuity and diagnostic plates for V2.05."""
import csv
import json
import sys
from pathlib import Path
import numpy as np
import bpy

HERE=Path(__file__).resolve().parent
sys.path[:0]=[str(HERE),str(HERE.parent/"scripts")]
from calf_math import quads
from calf_anatomy import Anatomy,basis16
from calf_parametric import ParametricCalf,CASES
from calf_adaptive import AdaptiveCalf
from verify_calf_reference import coords,inspect_topology,slices,points
from study_calf_adaptive import profiles,waves,OUT,PROBLEMS,study


def geometry(mesh,m):
    depth,p=slices(mesh)
    i=p.argmax()
    # On a small interval both P functions are monotone, possibly in opposite
    # directions. Cross-endpoint comparisons bound even an unsampled error.
    d=np.unique(np.r_[depth,m.depth,np.linspace(0,m.length,int(m.length*50)+1)])
    target=m.values(d)[:,0]
    cut=np.interp(d,depth,p)
    bound=max(max(abs(target[:-1]-cut[1:])),max(abs(target[1:]-cut[:-1])),max(abs(target-cut)))
    return dict(height=depth[-1]-depth[0],top=p[0],lower=p[-1],maximum=p[i],peak=depth[i],
                bound=bound,monotone=bool(np.all(np.diff(p[:i+1])>0) and np.all(np.diff(p[i:])<0)))


def diagnostics(key,args,before,after,z):
    body=[]
    def label(x,y,t):
        body.append(f'<text x="{x}" y="{y}" font-family="sans-serif" font-size="13">{t}</text>')
    label(16,23,f'{CASES[key][0]} · серый V2.04 / зелёный V2.05 · глубина от верхнего края, мм')
    for axis,name in enumerate(("Медиально","Латерально","Сзади","Спереди")):
        x=68+(axis%2)*445
        y=65+(axis//2)*226
        label(x,y-10,name)
        for k in range(2):
            pair=[]
            for curves in (before,after):
                v=curves[:,axis]
                if k:
                    slope=np.gradient(v,z)
                    v=np.gradient(slope,z)/(1+slope**2)**1.5
                pair.append(v)
            lo=min(v.min() for v in pair)
            hi=max(v.max() for v in pair)
            top=y+98*k
            label(x-60,top+9,f'{hi:.3f}')
            label(x-60,top+76,f'{lo:.3f}')
            body.append(f'<rect x="{x}" y="{top}" width="350" height="76" fill="none" stroke="#ddd"/>')
            for v,color in zip(pair,("#77808b","#007d68")):
                pts=points(np.column_stack((x+350*z/z[-1],top+76*(hi-v)/(hi-lo))))
                body.append(f'<polyline points="{pts}" fill="none" stroke="{color}" stroke-width="1.5"/>')
        label(x,y+193,f'0 — {args[0]} мм · вынос (мм) / кривизна (1/мм)')
    old=ParametricCalf(*args)
    new=AdaptiveCalf(*args)
    label(18,514,"Сечения на общих физических высотах · +X вправо (наружу), +Y вверх (вперёд)")
    for i,d in enumerate(old.depth):
        x=84+145*i
        y=622
        body.append(f'<path d="M{x-65} {y}h130 M{x} {y-85}v170" stroke="#ddd"/>')
        for m,color in [(old,"#77808b"),(new,"#007d68")]:
            xy=m.rings([d],256)[0,:,:2]*[1,-1]+[x,y]
            body.append(f'<polygon points="{points(xy)}" fill="none" stroke="{color}" stroke-width="1.6"/>')
        label(x-25,720,f'{d:.1f} мм')
    (OUT/f"{key}_profiles.svg").write_text('<svg xmlns="http://www.w3.org/2000/svg" width="920" height="740"><rect width="100%" height="100%" fill="white"/>'+''.join(body)+'</svg>',encoding='utf-8')


def continuity():
    result=[]
    fractions=np.linspace(0,1,71)
    for K in (.19,140/360,.55):
        for H in (.2,.3,150/350):
            base=np.array([350,360*(1-K),360,350*H])
            def coordinates(x):
                return AdaptiveCalf(*x,"right").rings(fractions*x[0],96)
            middle=coordinates(base)
            for i in range(4):
                step=np.zeros(4)
                step[i]=.02
                plus=coordinates(base+step)
                minus=coordinates(base-step)
                half=coordinates(base+step/2)
                norm=lambda v: np.linalg.norm(v,axis=2).max()
                result.append([K,H,i,norm(plus-middle),norm(half-middle),
                               norm(plus+minus-2*middle)])
    assert max(r[3] for r in result)<.1
    assert max(abs(2*r[4]-r[3]) for r in result)<.001
    return result


def verify():
    OUT.mkdir(exist_ok=True,parents=True)
    study()
    assert bpy.app.version==(5,1,2)
    assert abs(bpy.context.scene.unit_settings.scale_length*1000-1)<1e-6
    details={}
    wave_rows=[]
    def scan(tag,version,z,y):
        ws=waves(z,y)
        for w in ws:
            wave_rows.append([tag,version,*w])
        return list(ws[0]) if ws else []
    for key,(_, *args) in CASES.items():
        m=AdaptiveCalf(*args)
        mesh=bpy.data.objects["05_"+key].data
        inspect_topology(mesh)
        assert np.max(abs(coords(mesh)-m.grid().reshape(-1,3)))<2e-5
        raw=geometry(mesh,m)
        fine=m.grid(.625,192)
        trial=bpy.data.meshes.new("Проверка сходимости")
        trial.from_pydata(fine.reshape(-1,3).tolist(),[],quads(*fine.shape[:2]))
        trial.update()
        dense=geometry(trial,m)
        bpy.data.meshes.remove(trial)
        for measured in (raw,dense):
            assert abs(measured["height"]-args[0])<=.1 and abs(measured["peak"]-args[3])<=1
            assert abs(measured["maximum"]-args[2])<.5 and abs(measured["lower"]-args[1])<.5
            assert measured["monotone"] and measured["bound"]<.5
        z=np.linspace(0,args[0],args[0]*4+1)
        old=profiles(ParametricCalf(*args),z,384)
        new=profiles(m,z,384)
        before=scan(key,"04",z,old)
        after=scan(key,"05",z,new)
        grid=coords(mesh).reshape(-1,96,3)
        ext=np.column_stack((-grid[:,:,0].min(1),grid[:,:,0].max(1),-grid[:,:,1].min(1),grid[:,:,1].max(1)))
        mesh_wave=scan(key,"05_mesh_world", -grid[:,0,2],ext)
        details[key]=dict(mesh=raw,fine=dense,before=before,after=after,mesh_wave=mesh_wave,
                          gain=m.gain,min_weight=m.values(z)[:,3:].min(),levels=m.depth.tolist(),
                          circumferences=m.data[:,0].tolist())
        if key in PROBLEMS:
            diagnostics(key,args,old,new,z)
    mirror=coords(bpy.data.objects["05_reference"].data).reshape(-1,96,3)[:,(-np.arange(96))%96]*[-1,1,1]
    assert np.array_equal(mirror,coords(bpy.data.objects["05_left"].data).reshape(-1,96,3))
    repro={}
    for reference in "CD":
        m=AdaptiveCalf(350,220,360,105,"right",reference=reference)
        z=np.linspace(0,350,701)
        repro[reference]=np.linalg.norm(m.rings(z,256)-Anatomy(reference).rings(z,256),axis=2).max()
        assert repro[reference]<1e-9
    sweep=[]
    # 3x3 factorial at the endpoints and reference levels; extra intermediate grid points.
    ks=np.unique(np.r_[np.linspace(.1875,.55,13),140/360])
    hs=np.unique(np.r_[np.linspace(.2,150/350,13),.3])
    z=np.linspace(0,350,701)
    for k in ks:
        for h in hs:
            m=AdaptiveCalf(350,360*(1-k),360,350*h,"right")
            y=profiles(m,z,192)
            ws=waves(z,y)
            p=m.values(np.sort(np.r_[z,m.depth[2]]))[:,0]
            assert abs(max(p)-360)<1e-8 and m.values(z)[:,3:].min()>0
            sweep.append([k,h,len(ws),*(ws[0] if ws else ("",0,0,0,0,0))])
    # Out-of-envelope stress trials. Keep even poor or non-anatomical outcomes.
    stress=[]
    for k in (.04,.10,.65,.82):
        for h in (.06,.15,.55,.80):
            m=AdaptiveCalf(350,360*(1-k),360,350*h,"right")
            bounds=profiles(m,z,192)
            ws=waves(z,bounds)
            slopes=np.gradient(bounds,z,axis=0)
            curvature=np.gradient(slopes,z,axis=0)/(1+slopes**2)**1.5
            stress.append([k,h,len(ws),ws[0][3] if ws else 0.,m.gain,float(np.max(abs(curvature)))])
    for name,headers,rows in [
        ("stress",["K","H","excursions","amplitude_mm","gain","peak_abs_curvature_per_mm"],stress),
        ("waves",["case","version","side","from_mm","to_mm","amplitude_mm","span_mm","max_abs_curvature_per_mm"],wave_rows),
        ("sweep",["K","H","excursions","side","from_mm","to_mm","amplitude_mm","span_mm","max_abs_curvature_per_mm"],sweep),
        ("continuity",["K","H","input_index","step_002_mm","step_001_mm","second_difference_mm"],continuity())]:
        with (OUT/f"{name}.csv").open("w",newline="") as stream:
            writer=csv.writer(stream)
            writer.writerow(headers)
            writer.writerows(rows)
    details["reference_errors"]=repro
    (OUT/"checks.json").write_text(json.dumps(details,indent=2)+"\n")
    for k in CASES:
        v=details[k]
        print(k,v["before"],v["after"],v["mesh_wave"],v["mesh"],"fine",v["fine"]["bound"],"gain",v["gain"])
    print("sweep",len(sweep),"with excursions",sum(r[2]>0 for r in sweep),"worst",max(sweep,key=lambda r:r[6]),"reproduction",repro)


if __name__=="__main__":
    verify()
