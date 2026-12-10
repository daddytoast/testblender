"""Reopen the serialized study and independently test analytic and mesh cases."""
import time, csv, sys, json
from pathlib import Path
import numpy as np
import bpy
from mathutils.bvhtree import BVHTree
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from build_prosthesis_study import *
from calf_shell import shell_faces, CASES08


def from_rings(o,i):
    v=np.concatenate([o.reshape(-1,3),i.reshape(-1,3)])
    levels,n=o.shape[:2]
    faces=shell_faces(levels,n)
    region=np.repeat([0,1,2,3],[(levels-1)*n]*2+[n,n])
    return Space(v,np.vstack([faces[:,[0,1,2]],faces[:,[0,2,3]]]),np.tile(region,2))


def circular(n):
    angle=(np.arange(n)+.5)*2*np.pi/n
    ring=np.column_stack([np.cos(angle),np.sin(angle),np.zeros(n)])
    def rings(r):
        return r*ring[None,:,:]+np.linspace(0,-100,21)[:,None,None]*[0,0,1]
    return from_rings(rings(33),rings(30))


def independent(space,axis,n,levels):
    # Independent triangulated component collision and sampled surface distances.
    v,f=tube_mesh(axis,n)
    tube=BVHTree.FromPolygons(v.tolist(),f.tolist(),all_triangles=True)
    overlap=bool(space.material.overlap(tube))
    ring=v[:n]-axis.top
    samples=[axis.point(s)+ring for s in np.linspace(0,axis.length,levels)]
    for p in (axis.top,axis.bottom):
        samples.extend(p+ring*k/8 for k in range(8))
    dist=min(space.material.find_nearest(p)[3] for p in np.concatenate(samples))
    return overlap,dist


def save(name,rows):
    with (OUT/name).open("w",newline="") as stream:
        writer=csv.DictWriter(stream,fieldnames=rows[0],lineterminator="\n")
        writer.writeheader();writer.writerows(rows)


def main():
    assert bpy.app.version==(5,1,2)
    obj=next(o for o in bpy.context.scene.objects if o.get("method")=="normal_plane")
    saved=actual(obj)
    v0=saved.xyz.copy()
    obj.rotation_euler=(.3,-.4,.15);obj.location=(3,2,1)
    bpy.context.view_layer.update()
    np.testing.assert_allclose(actual(obj).xyz,v0,atol=.00005)
    obj.rotation_euler=(0,0,0);obj.location=(0,0,0)
    bpy.context.view_layer.update()
    controls=[]
    for n in (48,96,192):
        space=circular(n)
        flat=30*np.cos(np.pi/n)
        for label,x,tilt,start,end,expected,state in [
            ("concentric",0,0,10,90,20,"clear"),("offset",6,0,10,90,14,"clear"),
            ("tilted",3,5,10,90,30-(3+90*np.tan(np.deg2rad(5))+10*np.cos(np.deg2rad(5))),"clear"),
            ("touch",flat-10,0,10,90,0,"contact"),("cross",22,0,10,90,None,"penetration"),
            ("open_end",0,0,-10,60,20,"outside"),("exterior",52,0,10,90,9,"outside"),
            ("contained_material",31.5,0,10,90,None,"penetration")]:
            a=Axis.from_fields(1 if label=="contained_material" else 20,x,0,tilt,0,start,end)
            res=space.analyze(a)
            assert res["state"]==state,(label,res)
            if expected is not None:assert abs(res["upper_mm"]-expected)<33*(1-np.cos(np.pi/n))+.006
            controls.append(dict(case=label,n=n,expected=expected,**res))
    horiz=Axis([-8,0,-50],[8,0,-50],10)
    assert space.analyze(horiz)["state"]=="clear"
    threshold=space.analyze(Axis.from_fields(20,flat-12,0,0,0,10,90),required=2.00001)
    assert threshold["state"] in ("unknown","insufficient")
    assert space.directed(Axis.from_fields(20,0,0,0,0,-10,60),0,0) is None
    save("controls.csv",controls)
    rows=[]
    for j,key in enumerate(CASES08):
        for thickness in ([1.5,3,5] if key=="reference" else [[1.5,3,5][j%3]]):
            o,i,_=build(key,thickness)
            space=from_rings(o,i)
            if key=="reference" and thickness==3:
                np.testing.assert_allclose(space.xyz,saved.xyz,rtol=0,atol=.00005)
            L=-o[-1,0,2];side=CASES08[key][4]
            for k,(diam,x,y,ax,ay) in enumerate([(22,0,0,0,0),(30,5,-5,3,-3),(34,-10,10,-5,5),(30,20,-20,10,-10),(22,-20,20,-10,10),(30,0,0,3,-3)]):
                a=Axis.from_fields(diam,x,y,ax,ay,20,L-20,side)
                np.testing.assert_allclose(a.fields(side),(diam,x,y,ax,ay,20,L-20),atol=1e-10)
                np.testing.assert_allclose(a.frame@a.frame.T,np.eye(3),atol=1e-10)
                start=time.perf_counter()
                res=space.analyze(a)
                elapsed=time.perf_counter()-start
                cross,dist=independent(space,a,96,41)
                if res["state"]=="clear":assert not cross and dist+.003>=res["lower_mm"]
                if res["state"]=="penetration":assert cross
                rows.append(dict(form=key,t=thickness,diam=diam,x=x,y=y,ax=ax,ay=ay,seconds=elapsed,bvh_cross=cross,sampled_mm=dist,**res))
    save("matrix.csv",rows)
    configs=json.loads((OUT/"examples.json").read_text())
    validation=[]
    for config in configs:
        a=Axis.from_fields(*config["fields"])
        res=saved.analyze(a)
        assert res["state"]==config["state"]
        for n in (32,64,128,256):
            cross,dist=independent(saved,a,n,n+1)
            assert cross==(res["state"]=="penetration")
            validation.append(dict(state=res["state"],n=n,sampled_mm=dist,bvh_cross=cross,**{k:res[k] for k in ("lower_mm","upper_mm")}))
    assert [r["state"] for r in configs]==["clear","insufficient","penetration"]
    save("sampling.csv",validation)
    a=Axis.from_fields(*configs[0]["fields"])
    depths=[.25*a.length,.5*a.length,.75*a.length]
    for s in depths:
        seg=saved.axis_section(a,s)
        assert len(seg)>0 and abs((seg-a.point(s))@a.w).max()<1e-6
        hit=saved.directed(a,s,.4)
        assert abs(np.linalg.norm(hit[1]-a.point(s))-a.diameter/2-hit[0])<.001
    assert saved.directed(a,-1,0) is None
    # Compare independent Blender triangle diagonals with the fixed mathematical split.
    o,i,_=build("reference",3)
    math_result=from_rings(o,i).analyze(a)
    assert abs(math_result["upper_mm"]-saved.analyze(a)["upper_mm"])<.05
    finer=[]
    for step,n in ((5,48),(2.5,96),(1.25,192)):
        outer,inner,_=build("reference",3,step=step,n=n)
        res=from_rings(outer,inner).analyze(a)
        finer.append(dict(step=step,n=n,**res))
    save("shell_resolution.csv",finer)
    print("PASS",len(rows),"matrix",len(controls),"controls",len(validation),"sampling",flush=True)


if __name__=="__main__":main()
