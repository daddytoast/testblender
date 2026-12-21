"""Continuous axial extrema in the assembly frame, in mm."""
import math
from .geometry import rings, transform

VERSION = "D911.1"


def dot(a,b):
    return math.fsum(x*y for x,y in zip(a,b,strict=True))


def cross(a,b):
    x,y,z=a
    i,j,k=b
    return y*k-z*j,z*i-x*k,x*j-y*i


def axes(frame):
    origin,rotation=frame
    x,y,z=zip(*rotation,strict=True)
    if (len(origin)!=3 or not all(math.isfinite(v) for v in origin)
            or not all(abs(math.hypot(*v)-1)<1e-10 for v in (x,y,z))
            or not abs(dot(cross(x,y),z)-1)<1e-10):
        raise ValueError("Некорректная система координат")
    return x,y,z


def height(target,p):
    origin,u=target
    return dot([a-b for a,b in zip(p,origin,strict=True)],u)


def disk(target,center,axis,r):
    h=height(target,center)
    delta=r*math.hypot(*cross(target[1],axis))
    return h-delta,h+delta


def extent(target,frame,zones=None,side=None):
    x,y,z=axes(frame)
    limits=[]
    if zones is not None:
        for h,d in rings(zones):
            limits.extend(disk(target,transform(frame,(0,0,h)),z,d/2))
    else:
        a=math.radians(side["angle"])
        c,s=math.cos(a),math.sin(a)
        radial=tuple(c*i+s*j for i,j in zip(x,y))
        w,h=side["width"]/2,side["height"]/2
        for r in (side["radius"],side["radius"]+side["reach"]):
            if side["round"]:
                center=transform(frame,(r*c,r*s,side["center"]))
                limits.extend(disk(target,center,radial,w))
            else:
                for t in (-w,w):
                    for dz in (-h,h):
                        point=transform(frame,(r*c-t*s,r*s+t*c,side["center"]+dz))
                        limits.append(height(target,point))
    if not all(map(math.isfinite,limits)):
        raise ValueError("Недостаточная точность проекции")
    return min(limits),max(limits)


def clip(lo,hi,sources):
    # Numerical coincidence only. No physical clearance or clamp width.
    eps=64*math.ulp(max(1,abs(lo),abs(hi)))
    hits=[]
    for uid,(a,b) in sources.items():
        a,b=max(a,lo),min(b,hi)
        if a>b+eps:
            continue
        if a>b:
            a=b=min(hi,max(lo,a))
        hits.append(dict(uid=uid,start=a,end=b,touch=b-a<=eps))
    free=[]
    cursor=lo
    for hit in sorted(hits,key=lambda h:h["start"]):
        if hit["start"]>cursor+eps:
            free.append([cursor,hit["start"]])
        cursor=max(cursor,hit["end"])
    if hi>cursor+eps:
        free.append([cursor,hi])
    return dict(outside=free,hits=hits)


def calculate(rows,sides,frames,plan,local):
    for uid,_,_,_ in rows:
        item=local[uid]
        if not item["intervals"]:
            item.update(sources={},segments=[])
            continue
        try:
            target=frames[uid][0],axes(frames[uid])[2]
            sources={key:extent(target,frames[key],zones) for key,_,_,zones in rows if key!=uid}
            for side in sides:
                if side["owner"] != uid:
                    key=side["uid"]
                    sources[key]=extent(target,frames[side["owner"]],side=plan[key])
            item.update(sources=sources,segments=[clip(a,b,sources) for a,b,_ in item["intervals"]])
        except (KeyError,ValueError,TypeError,ArithmeticError):
            item.update(sources=None,segments=None,error="Неполные данные или неверные оси")
    return local
