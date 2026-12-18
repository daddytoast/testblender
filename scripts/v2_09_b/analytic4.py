"""Аналитические пары E. Точные сравнения двоичных входных чисел."""
from fractions import Fraction as Q
from itertools import product

from .frames import I, Pose
from .shapes import Box, Cylinder, Tube
from .mesh4 import bracket, norm, sub


def bounds(box,pose):
    return tuple((Q(c)-Q(h)/2,Q(c)+Q(h)/2) for c,h in zip(pose.t,box.size))


def nearest(a,b):
    if a[1]<b[0]:
        return a[1],b[0]
    if b[1]<a[0]:
        return a[0],b[1]
    center = (max(a[0],b[0])+min(a[1],b[1]))/2
    return center,center


def gap(a,b):
    p,q = zip(*(nearest(x,y) for x,y in zip(a,b)))
    return norm(sub(p,q)),p,q


def box_faces(rect):
    for i,axis in enumerate(rect):
        for x in axis:
            yield rect[:i]+((x,x),)+rect[i+1:]


def answer(relation,g,b,gw,bw,placement="unknown",reason="analytic"):
    def witness(pair):
        if not pair:
            return None
        a,b = pair
        return tuple(map(float,a)),tuple(map(float,b)),None,None,"primitive"
    return dict(g=g,b=b,gw=witness(gw),bw=witness(bw),relation=relation,
                placement=placement,reason=reason)


def boxes(a,b):
    dist,p,q = gap(a,b)
    if dist:
        d = bracket(dist)
        return answer("separate",d,d,(p,q),(p,q))
    interior = all(max(x,u)<min(y,v) for (x,y),(u,v) in zip(a,b))
    bd,s,t = min(gap(i,j) for i in box_faces(a) for j in box_faces(b))
    return answer("penetration" if interior else "contact",(0,0),bracket(bd),(p,q),(s,t))


def radial(a,pa,b,pb):
    """Сечение по линии центров, оси Z и общий y. b — сплошной цилиндр."""
    if pa.t[1]!=pb.t[1] or type(b)!=Cylinder:
        return None
    x,y,z = map(Q,pa.t)
    t = Q(pb.t[2])
    sign = 1 if pb.t[0]>=x else -1
    r,R = Q(getattr(a,"inner",0)),Q(a.radius)
    D,s = abs(Q(pb.t[0])-x),Q(b.radius)
    left,right = D-s,D+s
    az,bz = (z,z+Q(a.length)),(t,t+Q(b.length))
    placement = "unknown"
    if r:
        if right<=r and bz[1]>=az[0] and bz[0]<=az[1]:
            placement = "inside_lumen" if az[0]<=bz[0] and bz[1]<=az[1] else "crosses_end"
        elif left>R or bz[1]<az[0] or az[1]<bz[0]:
            placement = "exterior"
    def pt(i,j):
        return x+sign*i,y,j
    u,v = nearest((r,R),(left,right))
    h,k = nearest(az,bz)
    if u!=v or h!=k:
        d = bracket((u-v)**2+(h-k)**2)
        w = pt(u,h),pt(v,k)
        return answer("separate",d,d,w,w,placement)
    # Есть общая точка на луче. Для строгого вложения проверяются обе оси.
    w = pt(u,h)
    interior = left<R and right>r and max(az[0],bz[0])<min(az[1],bz[1])
    options = []
    if (not r or left>r) and right<R and az[0]<bz[0] and bz[1]<az[1]:
        options = [(pt(R,h),pt(right,h)),(pt(u,az[0]),pt(u,bz[0])),
                   (pt(u,az[1]),pt(u,bz[1]))]
        if r:
            options.append((pt(r,h),pt(left,h)))
    elif D+R<s and bz[0]<az[0] and az[1]<bz[1]:
        options = [(pt(-R,h),pt(left,h)),(pt(u,az[0]),pt(u,bz[0])),
                   (pt(u,az[1]),pt(u,bz[1]))]
    if options:
        d,p,q = min((norm(sub(p,q)),p,q) for p,q in options)
        return answer("penetration",(0,0),bracket(d),(w,w),(p,q),placement)
    # Пересечение границ в меридиональном сечении, иначе нужен общий метод.
    for i,j in product((r,R,left,right,u),az+bz+(h,)):
        if (r<=i<=R and left<=i<=right and az[0]<=j<=az[1] and bz[0]<=j<=bz[1]
                and (i==R or (r and i==r) or j in az) and (i in (left,right) or j in bz)):
            p = pt(i,j)
            return answer("penetration" if interior else "contact",(0,0),(0,0),(w,w),(p,p),placement)
    return None


def radial_box(a,pa,b,pb):
    rect = bounds(b,pb)
    x,y,z = map(Q,pa.t)
    r,R = Q(getattr(a,"inner",0)),Q(a.radius)
    az = z,z+Q(a.length)
    h,k = nearest(az,rect[2])
    if (rect[0][0]<x-R and x+R<rect[0][1] and rect[1][0]<y-R and y+R<rect[1][1]
            and rect[2][0]<z and az[1]<rect[2][1]):
        p = x+(r+R)/2,y,h
        options = []
        for i,ends in enumerate(((x-R,x+R),(y-R,y+R),az)):
            for endpoint,wall in zip(ends,rect[i]):
                v = [x,y,h] if i!=2 else list(p)
                v[i] = endpoint
                u = v.copy()
                u[i] = wall
                options.append((abs(endpoint-wall),v,u))
        d,s,t = min(options)
        return answer("penetration",(0,0),bracket(d*d),(p,p),(s,t))
    near = tuple(max(lo,min(c,hi))-c for (lo,hi),c in zip(rect,(x,y)))
    far = tuple(max((lo-c,hi-c),key=abs) for (lo,hi),c in zip(rect,(x,y)))
    outside = sum(u*u for u in near)>=R*R
    lumen = r and sum(u*u for u in far)<=r*r
    if not (outside or lumen):
        return None
    vec,radius = (near,R) if outside else (far,r)
    square = sum(c*c for c in vec)
    lo,hi = bracket(square)
    radial_lo = max(0,Q(lo)-radius if outside else radius-Q(hi))
    radial_hi = max(0,Q(hi)-radius if outside else radius-Q(lo))
    d = bracket(radial_lo**2+(h-k)**2)[0],bracket(radial_hi**2+(h-k)**2)[1]
    factor = float(radius)/hi
    p = float(x)+float(vec[0])*factor,float(y)+float(vec[1])*factor,h
    q = x+vec[0],y+vec[1],k
    relation = "contact" if square==radius**2 and h==k else "separate"
    placement = "unknown"
    if r:
        placement = ("exterior" if outside or h!=k else "inside_lumen"
                     if az[0]<=rect[2][0] and rect[2][1]<=az[1] else "crosses_end")
    return answer(relation,d,d,(p,q),(p,q),placement)


def permutation(R):
    """Pose уже проверила SO(3). Здесь требуются точные элементы перестановки."""
    return all(x in (-1,0,1) for row in R for x in row)


def analytic(a,pa,b,pb):
    if pa.R!=pb.R or not permutation(pa.R):
        return None
    # Меняем только базис. Вычитание общего начала в float потеряло бы младшие биты.
    rotation = Pose(pa.R)
    inverse = rotation.inverse()
    result = aligned(a,Pose(t=inverse.apply(pa.t)),b,Pose(t=inverse.apply(pb.t)))
    if result and pa.R!=I:
        for key in ("gw","bw"):
            p,q,*features = result[key]
            result[key] = (rotation.apply(p),rotation.apply(q),*features)
    return result


def aligned(a,pa,b,pb):
    if type(a)==type(b)==Box:
        return boxes(bounds(a,pa),bounds(b,pb))
    for one,p,two,q,reverse in ((a,pa,b,pb,False),(b,pb,a,pa,True)):
        if not isinstance(one,Cylinder):
            continue
        result = (radial_box(one,p,two,q) if type(two)==Box else
                  radial(one,p,two,q) if type(two)==Cylinder else None)
        if result:
            if reverse:
                for kind in ("bw","gw"):
                    s,t,*extra = result[kind]
                    result[kind] = (t,s,*extra)
            return result
    return None


def mask_boxes(a,b,mask):
    """Явное разбиение сырого пересечения на остаточные прямоугольные ячейки."""
    overlap = [(max(x,u),min(y,v)) for (x,y),(u,v) in zip(a,b)]
    if any(x>y for x,y in overlap):
        return "disjoint",(),None
    remainder = []
    for axis,(l,h) in enumerate(mask):
        x,y = overlap[axis]
        if l>y or h<x:
            return "outside",tuple(remainder+[tuple(overlap)]),None
        for interval in ((x,min(y,l)),(max(x,h),y)):
            if interval[0]<interval[1]:
                part = overlap.copy()
                part[axis] = interval
                remainder.append(tuple(part))
        overlap[axis] = max(x,l),min(y,h)
    return ("residual" if remainder else "masked"),tuple(remainder),tuple(overlap)
