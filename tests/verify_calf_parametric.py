"""Numerical and independent saved-mesh measurements for V2.04."""
from pathlib import Path
import copy
import csv
import json
import sys
import bpy
import numpy as np

HERE=Path(__file__).resolve().parent
sys.path[:0]=[str(HERE),str(HERE.parent/"scripts")]
from calf_parametric import ParametricCalf, CASES
from calf_math import ROOT, quads, segment_coefficients
from calf_anatomy import Anatomy, basis16
from verify_calf_reference import coords, inspect_topology, slices
from test_calf_math import turns, critical_points

OUT=ROOT/"renders/V2_04"


def cut_metrics(mesh,model):
    d,p=slices(mesh)
    # Include mathematical knots even if mesh coordinates rounded to float32.
    bounds=np.unique(np.r_[d,model.depth])
    candidates=list(bounds)
    for lo,hi in zip(bounds[:-1],bounds[1:]):
        if hi-lo<1e-10:
            continue
        mid=(lo+hi)/2
        k=np.searchsorted(model.depth[1:-1],mid,side="right")
        j=np.searchsorted(d[1:-1],mid,side="right")
        slope=(p[j+1]-p[j])/(d[j+1]-d[j])
        _,b,c,e=model.poly
        for t in np.roots([3*e[k,0],2*c[k,0],b[k,0]-slope]):
            if np.isreal(t) and lo<t.real+model.depth[k]<hi:
                candidates.append(t.real+model.depth[k])
    err=max(abs(np.interp(candidates,d,p)-model.values(candidates)[:,0]))
    idx=p.argmax()
    assert np.all(np.diff(p[:idx+1])>0) and np.all(np.diff(p[idx:])<0)
    return dict(height=d[-1]-d[0],top=p[0],lower=p[-1],maximum=p[idx],peak=d[idx],error=err)


def contract():
    failures=[]
    for args in [(0,220,360,105,"right"),(350,-1,360,105,"right"),(350,360,360,105,"right"),
                 (350,220,360,350,"right"),(350,220,360,0,"right"),(350,220,360,105,"?"),
                 (350,float("nan"),360,105,"right"),(350,220,float("inf"),105,"right"),
                 ("350",220,360,105,"right"),(350,220,360,300,"right")]:
        try:
            ParametricCalf(*args)
        except ValueError as exc:
            failures.append(str(exc))
        else:
            raise AssertionError(args)
    base=[350,220,360,105]
    for i,change in enumerate([20,15,25,-20]):
        args=base.copy()
        args[i]+=change
        m=ParametricCalf(*args,"right")
        d=critical_points(m,0)
        p=m.values(d)[:,0]
        np.testing.assert_allclose([m.depth[-1],p[-1],max(p),d[p.argmax()]],args,atol=1e-8,rtol=0)
        grid=m.grid()
        mesh=bpy.data.meshes.new("Проверка независимости")
        mesh.from_pydata(grid.reshape(-1,3).tolist(),[],quads(*grid.shape[:2]))
        mesh.update()
        measured=cut_metrics(mesh,m)
        bpy.data.meshes.remove(mesh)
        for field,target,tol in zip(("height","lower","maximum","peak"),args,(.1,.5,.5,1)):
            assert abs(measured[field]-target)<=tol
    reproduction={}
    for variant in "CD":
        m=ParametricCalf(*base,"right",reference=variant)
        depth=np.arange(0,350.1,.5)
        reference=Anatomy(variant)
        error=np.max(np.linalg.norm(m.rings(depth,256)-reference.rings(depth,256),axis=2))
        assert error<1e-9
        reproduction[variant]=error
    for derivative in range(3):
        t=np.linspace(-2,6,137)
        assert np.max(abs(basis16(t,derivative)-basis16(t+2*np.pi,derivative)))<1e-10
        assert np.max(abs(basis16([-1e-10],derivative)-basis16([1e-10],derivative)))<1e-7
    return dict(invalid=failures,independence_tests=4,reference_error_mm=reproduction)


def mathematical(m):
    a,b,c,e=m.poly
    h=np.diff(m.depth)[:-1,None]
    jumps=[np.max(abs(a[:-1]+h*(b[:-1]+h*(c[:-1]+h*e[:-1]))-a[1:])),
           np.max(abs(b[:-1]+h*(2*c[:-1]+3*h*e[:-1])-b[1:])),
           np.max(abs(2*c[:-1]+6*h*e[:-1]-2*c[1:]))]
    assert max(jumps)<1e-9
    assert np.allclose(m.values(m.depth),m.data,rtol=0,atol=1e-10)
    circle=copy.copy(m)
    constant=np.ones_like(m.data)
    constant[:,:3]=[80*np.pi,0,0]
    circle.poly=segment_coefficients(m.depth,constant,"B")
    assert np.max(abs(np.linalg.norm(circle.rings(m.depth)[:,:,:2],axis=2)-40))<1e-10
    depths=np.linspace(0,m.depth[-1],int(m.depth[-1]*4)+1)
    rings=m.rings(depths,384)
    polygon=np.linalg.norm(np.roll(rings,-1,axis=1)-rings,axis=2).sum(axis=1)
    chord_error=np.max(abs(polygon-m.values(depths)[:,0]))
    assert chord_error<.05
    candidates=critical_points(m,0)
    p=m.values(candidates)[:,0]
    assert abs(candidates[p.argmax()]-m.depth[2])<1e-8
    assert abs(b[2,0])<1e-10
    bounds=np.column_stack([rings[:,:,0].min(1),rings[:,:,0].max(1),rings[:,:,1].min(1),rings[:,:,1].max(1)])
    extrema=[depths[turns(y)].tolist() for y in bounds.T]
    # Translation-only comparison, independent of reflection and angular sampling.
    ref=Anatomy("C")
    fixed=m.data.copy()
    fixed[:,1:3]=ref.data[:,1:3]
    fixed_curve=segment_coefficients(m.depth,fixed,"B")
    fixed_model=copy.copy(m)
    fixed_model.poly=fixed_curve
    shift=np.linalg.norm(m.values(depths)[:,1:3]-fixed_model.values(depths)[:,1:3],axis=1)
    min_w=min(m.values(critical_points(m,j))[:,j].min() for j in range(3,19))
    return dict(C2_errors=jumps,turns_math=extrema,turn_amplitudes=[
        [float(y[np.searchsorted(depths,z)]) for z in zs] for y,zs in zip(bounds.T,extrema)],
        center_difference_mm=max(shift),chord_error=chord_error,min_weight=min_w)


def verify():
    assert bpy.app.version==(5,1,2)
    units=bpy.context.scene.unit_settings
    assert units.system=="METRIC" and abs(1000*units.scale_length-1)<1e-6
    OUT.mkdir(exist_ok=True,parents=True)
    results=contract()
    measurements=[]
    sections=[]
    for key,(title,*args) in CASES.items():
        m=ParametricCalf(*args)
        result=mathematical(m)
        obj=bpy.data.objects[key]
        assert obj.matrix_world.is_identity and not obj.modifiers
        mesh=obj.data
        inspect_topology(mesh)
        rings=coords(mesh).reshape(-1,96,3)
        assert np.max(abs(rings-m.grid()))<2e-5
        row=cut_metrics(mesh,m)
        depths=-rings[:,0,2]
        bounds=np.column_stack([rings[:,:,0].min(1),rings[:,:,0].max(1),rings[:,:,1].min(1),rings[:,:,1].max(1)])
        result["turns_mesh"]=[depths[turns(y)].tolist() for y in bounds.T]
        for j,z in enumerate(m.depth):
            xy=rings[np.argmin(abs(depths-z)),:,:2].copy()
            sign=1 if args[-1]=="right" else -1
            xy[:,0]*=sign
            radii=np.linalg.norm(xy-m.data[j,1:3],axis=1)
            w,ap=np.ptp(xy,axis=0)
            ext=xy[[xy[:,0].argmin(),xy[:,0].argmax(),xy[:,1].argmin(),xy[:,1].argmax()]]
            sections.append([key,z,w,ap,w/ap,radii[(sign*60)%96]-radii[(sign*84)%96],*ext.flatten()])
        trials=[]
        for step,n in [(2.5,192),(1.25,96),(1.25,192),(.625,192)]:
            grid=m.grid(step,n)
            trial=bpy.data.meshes.new("resolution trial")
            trial.from_pydata(grid.reshape(-1,3).tolist(),[],quads(*grid.shape[:2]))
            trial.update()
            trials.append(cut_metrics(trial,m))
            bpy.data.meshes.remove(trial)
        for actual in [row]+trials:
            for field,value,tol in zip(("height","lower","maximum","peak"),args[:4],(.1,.5,.5,1)):
                assert abs(actual[field]-value)<=tol,(key,actual)
            assert actual["error"]<.5
        assert trials[-1]["error"]<row["error"]
        result.update(mesh=row,trials=trials)
        results[key]=result
        measurements.append([key,*args,*row.values()])
    right=coords(bpy.data.objects["reference"].data).reshape(-1,96,3)
    left=coords(bpy.data.objects["left"].data).reshape(-1,96,3)
    results["mirror_max_error"]=float(abs(left-right[:,(-np.arange(96))%96]*[-1,1,1]).max())
    assert results["mirror_max_error"]==0
    for name,headers,rows in [
        ("sizes",["case","L_target","lower_target","maximum_target","peak_target","side","L_mesh","top_mesh","lower_mesh","maximum_mesh","peak_mesh","worst_perimeter_error"],measurements),
        ("sections",["case","depth","width","AP","width_AP","PM_minus_PL","medial_x_local","medial_y","lateral_x_local","lateral_y","back_x_local","back_y","front_x_local","front_y"],sections)]:
        with (OUT/f"{name}.csv").open("w",newline="") as stream:
            writer=csv.writer(stream)
            writer.writerow(headers)
            writer.writerows(rows)
    (OUT/"checks.json").write_text(json.dumps(results,indent=2,ensure_ascii=False)+"\n")
    for row in measurements:
        print(row)
    for key in CASES:
        r=results[key]
        print(key,"turns",r["turns_math"],r["turn_amplitudes"],"shift",r["center_difference_mm"],"fine",r["trials"][-1]["error"])
    print("reference errors",results["reference_error_mm"])


if __name__=="__main__":
    verify()
