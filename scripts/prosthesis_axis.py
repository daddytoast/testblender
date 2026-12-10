"""Finite mechanical envelope. Coordinates in the module frame, millimetres."""
from dataclasses import dataclass
import numpy as np


def unit(v):
    v=np.asarray(v,dtype=float)
    length=np.linalg.norm(v)
    if not np.isfinite(length) or length<=0:
        raise ValueError("Требуется ненулевой конечный вектор.")
    return v/length


@dataclass
class Axis:
    top: np.ndarray
    bottom: np.ndarray
    diameter: float

    def __post_init__(self):
        self.top=np.asarray(self.top,dtype=float)
        self.bottom=np.asarray(self.bottom,dtype=float)
        if (self.top.shape!=(3,) or self.bottom.shape!=(3,) or
            not np.isfinite([*self.top,*self.bottom,self.diameter]).all() or
            self.diameter<=0):
            raise ValueError("Нужны конечные точки и положительный диаметр.")
        self.w=unit(self.bottom-self.top)
        self.length=np.linalg.norm(self.bottom-self.top)
        # +X projected onto the normal plane. u x v = w.
        anchor=np.array([0.,1.,0.]) if abs(self.w[0])>1-1e-12 else np.array([1.,0.,0.])
        u=unit(anchor-self.w*np.dot(anchor,self.w))
        self.frame=np.stack([u,np.cross(self.w,u),self.w])

    @classmethod
    def from_fields(cls,diameter,x,y,ax,ay,d0,d1,side="right"):
        if d1<=d0 or side not in ("right","left") or max(abs(ax),abs(ay))>=90:
            raise ValueError("Недопустимая сторона или наклон.")
        sign=1 if side=="right" else -1
        slope=np.r_[sign*np.tan(np.deg2rad(ax)),np.tan(np.deg2rad(ay)),-1.]
        origin=np.array([sign*x,y,0.])
        return cls(origin+d0*slope,origin+d1*slope,diameter)

    def fields(self,side="right"):
        if side not in ("right","left"):
            raise ValueError("Недопустимая сторона.")
        sign=1 if side=="right" else -1
        if self.w[2]>=0:
            raise ValueError("Для полей глубины направьте ось сверху вниз. Горизонтальную задайте точками.")
        slope=self.w/-self.w[2]
        origin=self.top+self.top[2]*slope
        return (self.diameter,sign*origin[0],origin[1],*np.rad2deg(np.arctan([sign*slope[0],slope[1]])),
                -self.top[2],-self.bottom[2])

    def point(self,s):
        return self.top+self.w*s

    def radial(self,angle):
        return self.frame[0]*np.cos(angle)+self.frame[1]*np.sin(angle)

    def mesh(self,n):
        circle=np.array([self.radial(a) for a in np.arange(n)*2*np.pi/n])*self.diameter/2
        faces=[(i,(i+1)%n,n+(i+1)%n,n+i) for i in range(n)]
        return np.vstack([self.top+circle,self.bottom+circle]),faces+[tuple(reversed(range(n))),tuple(range(n,2*n))]


def sdf_gradient(p,r,length):
    """Signed distance to closed cylinder in orthonormal tube coordinates."""
    rho=np.linalg.norm(p[...,:2],axis=-1)
    radial=rho-r
    axial=abs(p[...,2]-length/2)-length/2
    pos=np.maximum(np.stack([radial,axial],axis=-1),0)
    norm=np.linalg.norm(pos,axis=-1)
    dist=norm+np.minimum(np.maximum(radial,axial),0)
    weights=pos/np.where(norm>0,norm,1)[...,None]
    weights=np.where((norm==0)[...,None],np.stack([radial>=axial,radial<axial],axis=-1),weights)
    grad=np.empty_like(p)
    grad[...,:2]=weights[...,0,None]*p[...,:2]/np.where(rho>0,rho,1)[...,None]
    grad[...,2]=weights[...,1]*np.sign(p[...,2]-length/2)
    return dist,grad


def minimum(axis,triangles,tol=.005):
    """Bound min cylinder SDF on the entire triangle union by convex supports."""
    tri=(np.asarray(triangles)-axis.top)@axis.frame.T
    best=np.inf
    witness=None
    for level in range(17):
        center=tri.mean(axis=1)
        low=np.full(len(tri),-np.inf)
        for sample in (center,tri[:,0],tri[:,1],tri[:,2]):
            value,grad=sdf_gradient(sample,axis.diameter/2,axis.length)
            i=np.argmin(value)
            if value[i]<best:
                best=float(value[i])
                witness=sample[i]@axis.frame+axis.top
            tangent=value+np.einsum("ijk,ik->ij",tri-sample[:,None],grad).min(axis=1)
            low=np.maximum(low,tangent)
        # Discarded triangles already had a lower bound >= best_at_pruning-tol.
        lower=min(float(low.min()),best-tol) if level else float(low.min())
        keep=low<best-tol
        if not keep.any() or level==16 or keep.sum()>200000:
            return lower,best,witness
        a,b,c=tri[keep].transpose(1,0,2)
        ab,bc,ca=(a+b)/2,(b+c)/2,(c+a)/2
        tri=np.concatenate([np.stack(v,axis=1) for v in [(a,ab,ca),(ab,b,bc),(ca,bc,c),(ab,bc,ca)]])


def section(triangles,point,normal):
    """Unordered intersection segments. Coplanar facets skipped, edges deduplicated."""
    t=np.asarray(triangles)
    h=(t-point)@unit(normal)
    mask=(h.min(1)<=1e-8)&(h.max(1)>=-1e-8)
    segments={}
    for face,d in zip(t[mask],h[mask]):
        zero=abs(d)<=1e-8
        if zero.all(): continue
        hits=list(face[zero])
        for a,b in [(0,1),(1,2),(2,0)]:
            if not zero[a] and not zero[b] and d[a]*d[b]<0:
                hits.append(face[a]+(face[b]-face[a])*d[a]/(d[a]-d[b]))
        if len(hits)==2:
            key=tuple(sorted(tuple(np.round(v,8)) for v in hits))
            segments[key]=hits
    return np.array(list(segments.values())).reshape(-1,2,3)


class Space:
    """Closed oriented shell mesh; region 1 is the inner skin."""
    def __init__(self,vertices,faces,regions):
        from mathutils.bvhtree import BVHTree
        self.xyz=np.asarray(vertices,dtype=float)
        self.faces=np.asarray(faces,dtype=int)
        self.tri=self.xyz[self.faces]
        self.inner=self.tri[np.asarray(regions)==1]
        def tree(f):
            return BVHTree.FromPolygons(self.xyz.tolist(),f.tolist(),all_triangles=True)
        self.wall=tree(self.faces[np.asarray(regions)==1])
        self.material=tree(self.faces)
        self.zmin,self.zmax=self.xyz[:,2].min(),self.xyz[:,2].max()

    def axis_section(self,axis,s):
        return section(self.inner,axis.point(s),axis.w)

    def directed(self,axis,s,angle):
        if not 0<=s<=axis.length: return None
        v=axis.radial(angle)
        hit,normal,_,d=self.wall.ray_cast(axis.point(s),v)
        if hit is None or np.dot(normal,v)>=0 or not self.zmin<=axis.point(s)[2]<=self.zmax: return None
        return d-axis.diameter/2,np.array(hit),np.array(normal)

    def analyze(self,axis,required=2.,eps=.02,tol=.005):
        if not 0<tol<eps<required: raise ValueError("Проверьте допуски.")
        lo,hi,hit=minimum(axis,self.tri,tol)
        rise=axis.diameter/2*np.linalg.norm(axis.frame[:2,2])
        outside=max(axis.top[2],axis.bottom[2])+rise>self.zmax+1e-7 or min(axis.top[2],axis.bottom[2])-rise<self.zmin-1e-7
        p=axis.point(axis.length/2)
        near,n,_,_=self.material.find_nearest(p)
        material=np.dot(p-np.array(near),n)<0
        # A disjoint cylinder may also lie wholly outside the shell.
        inner,n,_,_=self.wall.find_nearest(p)
        exterior=np.dot(p-np.array(inner),n)<0
        if hi < -eps or (lo>eps and material): state="penetration"
        elif lo>=-eps and hi<=eps: state="contact"
        elif lo<=eps: state="unknown"
        elif outside or exterior: state="outside"
        elif lo>=required: state="clear"
        elif hi<required: state="insufficient"
        else: state="unknown"
        gap = [0.,0.] if state=="penetration" else [max(0.,lo),max(0.,hi)]
        return dict(state=state,lower_mm=lo,upper_mm=hi,material_gap_mm=gap,
                    witness=hit.tolist(),outside_ends=bool(outside))
