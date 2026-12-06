"""Check serialized shell meshes and measure both skins independently by BVH."""
import csv
import json
import sys
import tempfile
from pathlib import Path
import bmesh
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from build_shell_study import *
from mathutils.bvhtree import BVHTree


def tree(xyz,tri):
    return BVHTree.FromPolygons(xyz.tolist(),tri.tolist(),all_triangles=True)


def topology(mesh,x,tri,n,k):
    bm=bmesh.new()
    bm.from_mesh(mesh)
    try:
        assert all(e.is_manifold and e.is_contiguous for e in bm.edges),"edge"
        assert all(v.is_manifold for v in bm.verts),"vertex"
        volume=bm.calc_volume(signed=True)
        assert volume>0,"volume"
    finally:
        bm.free()
    # Exact expected indexed faces imply one connected annulus with two skins
    # and precisely two annular rim strips. No disk fills either aperture.
    ids=np.empty(len(mesh.loops),dtype=np.int32)
    mesh.loops.foreach_get("vertex_index",ids)
    assert np.array_equal(ids.reshape(-1,4),shell_faces(k//n,n)),"index topology"
    r=x[tri]
    normal=np.cross(r[:,1]-r[:,0],r[:,2]-r[:,0])
    area=np.linalg.norm(normal,axis=1)
    assert min(area)>1e-8,"area"
    cent=r.mean(1)
    for mask,sign in [(tri.max(1)<k,1),(tri.min(1)>=k,-1)]:
        assert np.min(np.sum(cent[mask,:2]*normal[mask,:2],1)*sign)>0,"skin orientation"
    # Local projection certificate: every incident triangle has positive
    # projected angle, and the complete fan winds exactly once. Thus even
    # triangles sharing only this vertex cannot overlap beyond adjacency.
    vn=np.zeros_like(x)
    for j in range(3):
        np.add.at(vn,tri[:,j],normal/area[:,None])
    vn=unit(vn)
    winding=np.zeros(len(x))
    for j in range(3):
        axis=vn[tri[:,j]]
        a=r[:,(j+1)%3]-r[:,j]
        b=r[:,(j+2)%3]-r[:,j]
        cross=(normal*axis).sum(1)
        assert min(cross)>0,"folded adjacent triangles"
        dot=(a*b).sum(1)-(a*axis).sum(1)*(b*axis).sum(1)
        np.add.at(winding,tri[:,j],np.arctan2(cross,dot))
    assert np.max(abs(winding-2*np.pi))<1e-5,"overlapping vertex fan"
    bvh=tree(x,tri)
    pairs=np.asarray(bvh.overlap(bvh),dtype=int).reshape(-1,2)
    pairs=pairs[pairs[:,0]<pairs[:,1]]
    for i in range(0,len(pairs),50000):
        a,b=pairs[i:i+50000].T
        assert np.all(np.any(tri[a,:,None]==tri[b,None,:],axis=(1,2))),"nonadjacent intersection"
    assert bvh.ray_cast((0,0,x[:,2].max()+10),(0,0,-1))[0] is None,"blocked axial lumen"
    return volume


def stats(a,xyz,t):
    finite=np.isfinite(a)
    if not finite.any(): return {"miss":len(a)}
    vals=a[finite]
    idx=np.argmax(abs(vals-t))
    return dict(min=float(min(vals)),max=float(max(vals)),mean=float(np.mean(vals)),
                p95_error=float(np.quantile(abs(vals-t),.95)),p99_error=float(np.quantile(abs(vals-t),.99)),
                worst_xyz=xyz[finite][idx].tolist(),miss=int((~finite).sum()),count=len(vals))


def direct_ray(p,v,tri):
    """Float64 two-sided Möller–Trumbore for a missed interior BVH ray."""
    e1=tri[:,1]-tri[:,0]
    e2=tri[:,2]-tri[:,0]
    h=np.cross(v,e2)
    det=(e1*h).sum(1)
    ok=abs(det)>1e-12
    inv=np.divide(1.,det,out=np.zeros_like(det),where=ok)
    s=p-tri[:,0]
    u=(s*h).sum(1)*inv
    q=np.cross(s,e1)
    w=(q@v)*inv
    dist=(e2*q).sum(1)*inv
    hits=dist[ok&(u>=-1e-10)&(w>=-1e-10)&(u+w<=1+1e-10)&(dist>0)]
    return min(hits) if len(hits) else np.nan


def inspect(obj,step=2.5,stride=3,topo=True):
    mesh=obj.data
    n=obj["angles"]
    key=obj["case"]
    t=obj["thickness_mm"]
    m=model_for(key)
    x=np.empty(3*len(mesh.vertices),dtype="f")
    mesh.vertices.foreach_get("co",x)
    x=x.reshape(-1,3).astype(float)
    k=len(x)//2
    rings=x[:k].reshape(-1,n,3)
    ideal=m.grid(step,n)
    assert np.array_equal(ideal.astype("f"),rings),"outer changed"
    if obj["method"]=="normal_plane":
        inside=x[k:].reshape(rings.shape)
        assert np.array_equal(rings[:,:,2],inside[:,:,2])
        center=m.values(-ideal[:,0,2])[:,1:3].copy()
        if m.side=="left":center[:,0]*=-1
        # A horizontal ray from the section centre hits one outer polygon edge.
        # Check each inner vertex against that actual edge, at every level.
        vi=inside[:,:,:2]-center[:,None,:]
        vo=rings[:,:,:2]-center[:,None,:]
        angles=(np.arctan2(vi[:,:,1],vi[:,:,0])-np.arctan2(vo[:,0,1],vo[:,0,0])[:,None])%(2*np.pi)
        j=np.floor(angles*n/(2*np.pi)).astype(int)%n
        row=np.arange(len(rings))[:,None]
        v0=vo[row,j]
        edge=vo[row,(j+1)%n]-v0
        rel=vi-v0
        assert np.min(edge[:,:,0]*rel[:,:,1]-edge[:,:,1]*rel[:,:,0])>0,"inner vertex outside"
    mesh.calc_loop_triangles()
    tri=np.empty(3*len(mesh.loop_triangles),dtype="i")
    mesh.loop_triangles.foreach_get("vertices",tri)
    tri=tri.reshape(-1,3)
    volume=topology(mesh,x,tri,n,k) if topo else None
    d=-ideal[:,0,2]
    vn=normals(m,d,n).reshape(-1,3)
    wall=[tri[tri.max(1)<k],tri[tri.min(1)>=k]]
    bv=[tree(x,tr) for tr in wall]
    assert not bv[0].overlap(bv[1]),"skins intersect"
    out=dict(case=key,method=obj["method"],t=t,step=step,n=n,stride=stride,
             volume_mm3=volume,build_seconds=obj["build_seconds"],
             end_z=[x[k:k+n,2].min(),x[k:k+n,2].max(),x[-n:,2].min()+m.length,x[-n:,2].max()+m.length])
    for side in range(2):
        verts=np.arange(k).reshape(-1,n)[::stride,::stride].ravel()+side*k
        faces=wall[side][::2*stride*stride+1]
        ids=np.vstack((np.repeat(verts[:,None],3,axis=1),faces))
        p=x[ids].mean(1)
        correspond=x[(ids+(1-2*side)*k)].mean(1)
        # Reverse rays use the physical inner triangle/vertex normals.
        if side:
            norm=np.empty(len(mesh.vertices)*3,dtype="f")
            # Derive normals solely from inner triangle geometry, excluding rims.
            faces_xyz=x[wall[1]]
            raw=np.cross(faces_xyz[:,1]-faces_xyz[:,0],faces_xyz[:,2]-faces_xyz[:,0])
            iv=np.zeros_like(x)
            for j in range(3):np.add.at(iv,wall[1][:,j],raw)
            direction=-unit(iv[ids].mean(1))
        else:
            direction=-unit(vn[ids].mean(1))
        other=bv[1-side]
        near=np.fromiter((other.find_nearest(pt)[3] for pt in p),float)
        ray=np.array([other.ray_cast(pt,v)[3] for pt,v in zip(p,direction)],dtype=float)
        body=np.minimum(-p[:,2],m.length+p[:,2])>=2*t
        group="inner" if side else "outer"
        missed=np.flatnonzero(body & ~np.isfinite(ray))
        out[group+"_fallback"]=[]
        for i in missed:
            ray[i]=direct_ray(p[i],direction[i],x[wall[1-side]])
            out[group+"_fallback"].append([*p[i],ray[i]])
        for label,mask in [("wall",body),("ends",~body)]:
            out[group+"_"+label]={metric:stats(a[mask],p[mask],t) for metric,a in
                                  [("pair",np.linalg.norm(correspond-p,axis=1)),("ray",ray),("nearest",near)]}
        if key=="reference" and t==3 and not side and stride==3 and step==2.5:
            np.savetxt(OUT/(obj["method"]+"_map.csv"),np.column_stack((p,near-t,body)),delimiter=",",fmt="%.6f",header="x,y,z,nearest_error_mm,body")
    return out


def reopened(tmp,key,t,step,n,method="normal_plane",stride=3):
    obj=construct(key,t,method,step,n)
    path=str(Path(tmp)/"trial.blend")
    name=obj.name
    bpy.data.libraries.write(path,{obj})
    mesh=obj.data
    bpy.data.objects.remove(obj,do_unlink=True)
    bpy.data.meshes.remove(mesh)
    with bpy.data.libraries.load(path) as (source,dest):
        dest.objects=[name]
    obj=dest.objects[0]
    try:
        return inspect(obj,step,stride)
    finally:
        mesh=obj.data
        bpy.data.objects.remove(obj,do_unlink=True)
        bpy.data.meshes.remove(mesh)


def main():
    assert bpy.app.version==(5,1,2)
    assert bpy.context.scene.unit_settings.system=="METRIC" and abs(bpy.context.scene.unit_settings.scale_length-.001)<1e-8
    results=[]
    def record(fn,**info):
        try: row=fn()
        except Exception as exc:
            row=dict(**info,error=repr(exc))
        results.append(row)
        print(info,"OK" if "error" not in row else row["error"],flush=True)
        (OUT/"measurements.json").write_text(json.dumps(results,indent=1))
    for obj in bpy.context.scene.objects:
        record(lambda:inspect(obj),case=obj["case"],method=obj["method"],t=3)
    with tempfile.TemporaryDirectory() as tmp:
        for key in CASES08:
            for t in (1.5,2,2.5,4,5):
                record(lambda:reopened(tmp,key,t,2.5,96),case=key,method="normal_plane",t=t)
        for step,n,stride in [(2.5,96,1),(1.25,192,3),(1.25,192,1)]:
            record(lambda:reopened(tmp,"reference",3,step,n,stride=stride),case="reference",method="convergence",t=3)
    for t in (0,-1,float("nan"),80):
        try: build("reference",t)
        except ValueError as ex: print("Expected rejection",t,str(ex))
        else: raise AssertionError(t)
    if any("error" in r for r in results):
        raise AssertionError("Есть ошибки геометрии, см. measurements.json")
    for r in results:
        if r["method"]!="normal_plane": continue
        assert max(abs(z) for z in r["end_z"])<1e-4
        for side in ("outer_wall","inner_wall"):
            for metric in ("ray","nearest"):
                s=r[side][metric]
                assert s["miss"]==0 and max(abs(s[k]-r["t"]) for k in ("min","max"))<=.1,(r["case"],r["t"],side,metric)


if __name__=="__main__":
    main()
