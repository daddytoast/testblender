"""Indexed shell in physical millimeters. V2.07 is imported read-only."""
import sys
from pathlib import Path
import numpy as np
import bpy
from mathutils.bvhtree import BVHTree

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"addons/v2_07"))
from nakladka_v2.core.calf_control import ControlledCalf
from nakladka_v2.core.calf_parametric import CASES
from nakladka_v2.core.calf_math import quads
from nakladka_v2.core.calf_anatomy import basis16

CASES08={k:(*v[1:],"C",None) for k,v in CASES.items()}
CASES08["D"]=(350,220,360,105,"right","D",None)
for top in (260,350):
    CASES08[f"top{top}"]=(350,220,360,105,"right","C",top)
for top in (260,302,350):
    CASES08[f"windows{top}"]=(400,200,390,120,"right","C",top)


def model_for(key):
    *args,ref,upper=CASES08[key]
    return ControlledCalf(*args,reference=ref,upper=upper)


def unit(v):
    size=np.linalg.norm(v,axis=-1,keepdims=True)
    if np.min(size)<=0:
        raise ValueError("Вырожденная касательная")
    return v/size


def normals(m,d,n,h=.02):
    # Derivative in physical depth: central in bulk, second-order one-sided at ends.
    length=m.length
    mid=np.clip(d,h,length-h)
    dd=(m.rings(mid+h,n)-m.rings(mid-h,n))/(2*h)
    for mask,sgn in [(d<h,1),(d>length-h,-1)]:
        x=d[mask]
        if len(x):
            dd[mask]=sgn*(-3*m.rings(x,n)+4*m.rings(x+sgn*h,n)-m.rings(x+sgn*2*h,n))/(2*h)
    t=np.arange(n)*2*np.pi/n
    left=m.side=="left"
    angle=-t if left else t
    weights=m.values(d)[:,3:]
    # The angle-independent positive normalization factor cancels in the unit normal.
    q=weights@basis16(angle).T
    dq=weights@basis16(angle,1).T
    tx=dq*np.cos(angle)-q*np.sin(angle)
    ty=dq*np.sin(angle)+q*np.cos(angle)
    dt=np.stack((tx,-ty if left else ty,np.zeros_like(tx)),axis=-1)
    return unit(np.cross(dd,dt))


def shell_faces(l,n):
    wall=np.asarray(quads(l,n))
    j=np.arange(n)
    k=(j+1)%n
    off=l*n
    top=np.stack((j,k,k+off,j+off),axis=1)
    base=top[:,::-1]+(l-1)*n
    return np.vstack((wall,wall[:,::-1]+off,top,base))


def build(key,t,method="normal_plane",step=2.5,n=96):
    if not np.isfinite(t) or t<=0:
        raise ValueError("Толщина должна быть конечной и положительной")
    m=model_for(key)
    rings=m.grid(step,n)
    d=-rings[:,0,2]
    ns=normals(m,d,n)
    values=m.values(d)
    centers=values[:,1:3].copy()
    if m.side=="left":
        centers[:,0]*=-1
    rad=rings[:,:,:2]-centers[:,None,:]
    if t>=np.linalg.norm(rad,axis=2).min():
        raise ValueError("Толщина достигает минимального радиуса. Построение вне проверяемой области.")
    natural=rings-t*ns
    source=np.broadcast_to(d[:,None],rings.shape[:2]).copy()
    if method=="radial":
        inner=rings.copy()
        inner[:,:,:2]-=t*unit(rad)
    elif method=="normal_raw":
        inner=natural
    elif method=="normal_plane":
        # Intersect extended offset polylines at fixed theta with each horizontal plane.
        # Extend the offset itself with its one-sided tangent. Never move an endpoint vertically.
        inner=np.empty_like(rings)
        for j in range(n):
            line=natural[:,j]
            delta=2*t+.1
            near=np.array([0,.02,m.length-.02,m.length])
            # endpoint tangents are computed in batch below the first time through.
            if j==0:
                ends=m.rings(near,n)-t*normals(m,near,n)
                top=(ends[1]-ends[0])/.02
                bottom=(ends[-1]-ends[-2])/.02
            path=np.vstack((line[0]-delta*top[j],line,line[-1]+delta*bottom[j]))
            z=-path[:,2]
            if np.any(np.diff(z)<=0) or z[0]>0 or z[-1]<m.length:
                raise ValueError("Внутренняя направляющая не даёт единственного сечения")
            for axis in (0,1):
                inner[:,j,axis]=np.interp(d,z,path[:,axis])
            inner[:,j,2]=-d
            source[:,j]=np.interp(d,z,np.r_[d[0]-delta,d,d[-1]+delta])
    else:
        raise ValueError(method)
    return rings,inner,source


def mesh_obj(name,outer,inner,source,method,t,key):
    l,n=outer.shape[:2]
    mesh=bpy.data.meshes.new(name)
    mesh.from_pydata(np.vstack((outer.reshape(-1,3),inner.reshape(-1,3))).tolist(),[],shell_faces(l,n).tolist())
    mesh.update()
    region=mesh.attributes.new("shell_region","INT","FACE")
    region.data.foreach_set("value",np.repeat([0,1,2,3],[(l-1)*n,(l-1)*n,n,n]).astype("i"))
    a=mesh.attributes.new("source_depth_mm","FLOAT","POINT")
    a.data.foreach_set("value",np.r_[-outer[:,:,2].ravel(),source.ravel()].astype("f"))
    obj=bpy.data.objects.new(name,mesh)
    obj["case"]=key
    obj["method"]=method
    obj["thickness_mm"]=t
    obj["angles"]=n
    return obj


def solid(key,t,simple=False,scale=1.):
    rings=model_for(key).grid()
    l,n=rings.shape[:2]
    mesh=bpy.data.meshes.new("Solidify input")
    mesh.from_pydata((rings.reshape(-1,3)/scale).tolist(),[],quads(l,n))
    obj=bpy.data.objects.new("Solidify probe",mesh)
    bpy.context.scene.collection.objects.link(obj)
    obj.scale=(scale,)*3
    mod=obj.modifiers.new("Толщина","SOLIDIFY")
    mod.solidify_mode="EXTRUDE" if simple else "NON_MANIFOLD"
    mod.nonmanifold_thickness_mode="CONSTRAINTS"
    mod.use_even_offset=True
    mod.offset=-1
    mod.thickness=t
    mod.use_rim=True
    mod.thickness_clamp=0
    dep=bpy.context.evaluated_depsgraph_get()
    ev=obj.evaluated_get(dep)
    result=bpy.data.meshes.new_from_object(ev)
    bpy.data.objects.remove(obj,do_unlink=True)
    bpy.data.meshes.remove(mesh)
    xyz=np.array([v.co[:] for v in result.vertices])*scale
    # Complex Solidify can reorder the vertices. Reconstruct the inner-index
    # correspondence from connectivity, starting with rim edges, then following quads.
    from mathutils.kdtree import KDTree
    tree=KDTree(len(xyz))
    for i,pt in enumerate(xyz):tree.insert(pt,i)
    tree.balance()
    pairs=[tree.find(pt)[1:] for pt in rings.reshape(-1,3)]
    assert max(dist for _,dist in pairs)<1e-4
    outer=[i for i,_ in pairs]
    remaining=set(range(len(xyz)))-set(outer)
    assert len(remaining)==l*n
    neighbors=[set() for _ in xyz]
    for e in result.edges:
        a,b=e.vertices
        neighbors[a].add(b)
        neighbors[b].add(a)
    row=[next(iter(neighbors[o]&remaining)) for o in outer[:n]]
    inner=[]
    for level in range(l):
        inner.extend(row)
        remaining.difference_update(row)
        if level<l-1:
            row=[next(iter(neighbors[i]&remaining)) for i in row]
    # Check that regenerated indexing has exactly the modifier's face sets.
    order=np.array(outer+inner)
    faces={tuple(sorted(f.vertices)) for f in result.polygons}
    assert all(tuple(sorted(face)) in faces for face in order[shell_faces(l,n)])
    bpy.data.meshes.remove(result)
    return rings,xyz[inner].reshape(rings.shape),np.broadcast_to(-rings[:,:1,2],(l,n)).copy()


def wall_tree(rings):
    faces=np.asarray(quads(*rings.shape[:2]))
    tris=np.vstack((faces[:,[0,1,2]],faces[:,[0,2,3]]))
    return BVHTree.FromPolygons(rings.reshape(-1,3).tolist(),tris.tolist(),all_triangles=True)


def probe(key,t,outer,inner,stride=3):
    d=-outer[:,0,2]
    normal=normals(model_for(key),d,outer.shape[1])
    tree=wall_tree(inner)
    result=[]
    # Two distinct locations per sampled cell: vertex and interior of triangle.
    n=outer.shape[1]
    for i in range(0,len(d)-1,stride):
        for j in range(0,n,stride):
            k=(j+1)%n
            for ids in [[(i,j)],[(i,j),(i+1,j),(i+1,k)]]:
                ix=tuple(zip(*ids))
                p=outer[ix].mean(0)
                v=unit(normal[ix].mean(0))
                along=tree.ray_cast(p,-v)[3]
                nearest=tree.find_nearest(p)[3]
                result.append([*p,np.linalg.norm(inner[ix].mean(0)-p),
                               np.nan if along is None else along,nearest,
                               min(-p[2],d[-1]+p[2])>=2*t])
    return np.array(result)
