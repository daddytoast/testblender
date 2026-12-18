"""Статика треугольников. Точные предикаты на общей двоичной решётке.
Координаты входа и коэффициенты Pose трактуются как записанные числа.
"""
from collections import defaultdict
from dataclasses import dataclass
from fractions import Fraction as Q
from functools import lru_cache
from heapq import heappop, heappush
from math import sqrt, nextafter, inf

from .frames import Vec, require, vector
from .records import Ref, check_ref

Face = tuple[int,int,int]
LIMIT_MM = 10**6


@dataclass(frozen=True)
class Mesh:
    ref: Ref
    vertices: tuple[Vec,...]
    faces: tuple[Face,...]

    def __post_init__(self):
        check_ref(self.ref,"mesh")
        require(type(self.vertices) is tuple and type(self.faces) is tuple
                and self.vertices and self.faces,"Пустая сетка")
        for p in self.vertices:
            require(type(p) is tuple and all(abs(x)<=LIMIT_MM for x in vector(p)),"Диапазон сетки")
        for f in self.faces:
            require(type(f) is tuple and len(f)==3 and all(type(i) is int and
                    0<=i<len(self.vertices) for i in f),"Индекс грани")


def sub(a,b):
    return a[0]-b[0],a[1]-b[1],a[2]-b[2]


def dot(a,b):
    return a[0]*b[0]+a[1]*b[1]+a[2]*b[2]


def cross(a,b):
    return (a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0])


def norm(a):
    return dot(a,a)


def mul(a,t):
    return a[0]*t,a[1]*t,a[2]*t


def mix(a,u,n,d):
    return (a[0]*d+u[0]*n,a[1]*d+u[1]*n,a[2]*d+u[2]*n)


def world(mesh,pose):
    rows = tuple(tuple(map(Q,row)) for row in pose.R)
    return tuple(tuple(dot(row,p)+t for row,t in zip(rows,map(Q,pose.t)))
                 for p in (tuple(map(Q,v)) for v in mesh.vertices))


def scale_for(points):
    return max(v.denominator for p in points for v in p)


def scaled(points,k):
    return tuple(tuple(x.numerator*(k//x.denominator) for x in p) for p in points)


def bracket(q):
    """Два соседних float, заключающих sqrt(q), с точной проверкой."""
    require(0<=q<=(10*LIMIT_MM)**2,"Квадрат расстояния вне диапазона B.4")
    if not q:
        return (0,0)
    # Перед извлечением корня нормируем показатель двойки.
    e = (q.numerator.bit_length()-q.denominator.bit_length())//2
    from math import ldexp
    x = ldexp(sqrt(float(q/Q(2)**(2*e))),e)
    lo = hi = x
    while Q(lo)**2>q:
        lo = nextafter(lo,0)
    while Q(hi)**2<q:
        hi = nextafter(hi,inf)
    return lo,hi


def aabb(points):
    return tuple((min(c),max(c)) for c in zip(*points))


def lower(a,b):
    return sum(max(0,l-y,x-h)**2 for (l,h),(x,y) in zip(a,b))


def edges(t):
    return ((t[0],t[1]),(t[1],t[2]),(t[2],t[0]))


class Triangle:
    def __init__(self,vertices,f):
        self.ids = f
        self.v = tuple(vertices[i] for i in f)
        self.box = aabb(self.v)
        a,b,c = self.v
        self.normal = cross(sub(b,a),sub(c,a))
        self.planes = tuple((p,cross(self.normal,sub(q,p))) for p,q in edges(self.v))

    def inside(self,p,d=1):
        # Для p/d в плоскости треугольника. 0 — край, 1 — внутри, -1 — снаружи.
        values = [dot(n,sub(p,mul(o,d))) for o,n in self.planes]
        m = min(values)
        return (m>0)-(m<0)


def intersects(p,q,t):
    """Точные точки пересечения отрезка и грани, включая отрезок в плоскости."""
    a = dot(t.normal,sub(p,t.v[0]))
    b = dot(t.normal,sub(q,t.v[0]))
    if a*b>0:
        return
    if a or b:
        d = abs(a-b)
        point = mix(p,sub(q,p),abs(a),d)
        state = t.inside(point,d)
        if state>=0:
            yield point,d,a*b<0 and state==1
        return
    # Копланарная отсечка по трём полуплоскостям.
    l,k,h,m = 0,1,1,1
    for o,n in t.planes:
        u,v = dot(n,sub(p,o)),dot(n,sub(q,o))
        if max(u,v)<0:
            return
        if u<0 and -u*k>l*(v-u):
            l,k = -u,v-u
        if v<0 and u*m<h*(u-v):
            h,m = u,u-v
    if l*m<=h*k:
        yield mix(p,sub(q,p),l,k),k,False
        if l*m<h*k:
            yield mix(p,sub(q,p),h,m),m,False


def intersections(a,b):
    for x,y in ((a,b),(b,a)):
        for p,q in edges(x.v):
            yield from intersects(p,q,y)


def invalid_meeting(a,b):
    common = set(a.ids).intersection(b.ids)
    if len(common)==2 and norm(cross(a.normal,b.normal)):
        return False  # две плоскости встречаются только по общей прямой
    shared = [p for i,p in zip(a.ids,a.v) if i in common]
    for p,d,_ in intersections(a,b):
        if not shared:
            return True
        if len(shared)==1 and p!=mul(shared[0],d):
            return True
        if len(shared)==2 and norm(cross(sub(p,mul(shared[0],d)),sub(*shared))):
            return True
    return False


def locate(p,tris):
    """Чётность двух регулярных лучей. Пограничные направления заменяются."""
    for t in tris:
        if dot(t.normal,sub(p,t.v[0]))==0 and t.inside(p)>=0:
            return "boundary"
    first = None
    for k in range(1,20):
        ray = (1,k,k*k+1)
        hits = 0
        for t in tris:
            a = dot(t.normal,sub(t.v[0],p))
            b = dot(t.normal,ray)
            if not b and not a:
                break
            if a*b<=0:
                continue
            inside = t.inside(mix(p,ray,abs(a),abs(b)),abs(b))
            if inside==0:
                break
            hits += inside>0
        else:
            result = "inside" if hits%2 else "outside"
            if first is not None:
                return first if first==result else "unknown"
            first = result
    return "unknown"


@lru_cache(maxsize=64)
def validate_mesh(mesh):
    """Проверяется исходная сетка. Невырожденное аффинное отображение сохраняет топологию."""
    local = tuple(tuple(map(Q,v)) for v in mesh.vertices)
    v = scaled(local,scale_for(local))
    faces = mesh.faces
    if len(set(v))!=len(v):
        return "duplicate_vertex",()
    if len({tuple(sorted(f)) for f in faces})!=len(faces):
        return "duplicate_face",()
    triangles = tuple(Triangle(v,f) for f in faces)
    adj = [set() for f in faces]
    uses,stars = defaultdict(list),defaultdict(set)
    for i,t in enumerate(triangles):
        if not norm(t.normal):
            return "degenerate",()
        for a,b in edges(t.ids):
            uses[min(a,b),max(a,b)].append((i,a<b))
            stars[a].add(i)
    if any(len(x)>2 for x in uses.values()):
        return "nonmanifold_edge",()
    opened = False
    for pair in uses.values():
        if len(pair)!=2:
            opened = True
            continue
        (i,u),(j,w) = pair
        if u==w:
            return "winding",()
        adj[i].add(j)
        adj[j].add(i)
    if not opened and len(stars)!=len(v):
        return "unused_vertex",()

    def connected(pool):
        seen = set()
        todo = [min(pool)]
        while todo:
            i = todo.pop()
            if i not in seen:
                seen.add(i)
                todo.extend((adj[i]&pool)-seen)
        return seen

    if any(connected(star)!=star for star in stars.values()):
        return "nonmanifold_vertex",()
    order = sorted(range(len(faces)),key=lambda i:triangles[i].box[0][0])
    for k,i in enumerate(order):
        a = triangles[i]
        for j in order[k+1:]:
            b = triangles[j]
            if b.box[0][0]>a.box[0][1]:
                break
            if not lower(a.box,b.box) and invalid_meeting(a,b):
                return "self_intersection",()
    remain = set(order)
    components = []
    while remain:
        part = connected(remain)
        components.append(tuple(sorted(part)))
        remain -= part
    # Открытый край допустим только после проверки всех остальных дефектов.
    if opened:
        return "open",tuple(components)
    for c in components:
        seed = triangles[c[0]].v[0]
        depth = 0
        for other in components:
            if other==c:
                continue
            side = locate(seed,[triangles[i] for i in other])
            if side not in ("inside","outside"):
                return "ambiguous_shell",()
            depth += side=="inside"
        volume6 = sum(dot(triangles[i].normal,triangles[i].v[0]) for i in c)
        if volume6*(-1)**depth<=0:
            return "shell_orientation",()
    return "valid",tuple(components)


class Tree:
    def __init__(self,tris,ids):
        self.box = aabb([p for i in ids for p in tris[i].v])
        self.count = len(ids)
        if len(ids)==1:
            self.id = ids[0]
            return
        axis = max(range(3),key=lambda j:self.box[j][1]-self.box[j][0])
        order = sorted(ids,key=lambda i:(sum(tris[i].box[axis]),i))
        k = len(order)//2
        self.children = Tree(tris,order[:k]),Tree(tris,order[k:])


class Best:
    """Квадрат текущей верхней границы, пара точек и индексы граней."""
    def __init__(self):
        self.num = None
        self.den = 1
        self.transverse = None

    def offer(self,p,q,d,i,j):
        n = norm(sub(p,q))
        if self.num is None or n*self.den<self.num*d*d:
            self.num,self.den = n,d*d
            self.witness = (p,q,d,i,j)

    def visit(self,x,y,i,j):
        crossing = False
        if not lower(x.box,y.box):
            for side,(a,b) in enumerate(((x,y),(y,x))):
                for edge,(s,t) in enumerate(edges(a.v)):
                    for p,d,proper in intersects(s,t,b):
                        self.offer(p,p,d,i,j)
                        if proper and self.transverse is None:
                            self.transverse = p,d,i,j,side,edge
                        crossing |= proper
        if self.num==0:
            return crossing
        for a,b in ((x,y),(y,x)):
            n = b.normal
            nn = norm(n)
            for p in a.v:
                h = dot(n,sub(p,b.v[0]))
                proj = mix(p,n,-h,nn)
                if b.inside(proj,nn)>=0:
                    u,v = mul(p,nn),proj
                    self.offer(u if a is x else v,v if a is x else u,nn,i,j)
                for q,r in edges(b.v):
                    e = sub(r,q)
                    d = norm(e)
                    f = min(d,max(0,dot(e,sub(p,q))))
                    u,v = mul(p,d),mix(q,e,f,d)
                    self.offer(u if a is x else v,v if a is x else u,d,i,j)
        for p,q in edges(x.v):
            u = sub(q,p)
            for r,s in edges(y.v):
                v,w = sub(s,r),sub(r,p)
                axis = cross(u,v)
                d = norm(axis)
                if d:
                    f = dot(cross(w,v),axis)
                    h = dot(cross(w,u),axis)
                    if 0<f<d and 0<h<d:
                        self.offer(mix(p,u,f,d),mix(r,v,h,d),d,i,j)
        return False


def search(a,b,budget):
    best = Best()
    queue = []
    serial = 0
    def push(x,y):
        nonlocal serial
        serial += 1
        heappush(queue,(lower(x.box,y.box),serial,x,y))
    push(Tree(a,list(range(len(a)))),Tree(b,list(range(len(b)))))
    best.offer(a[0].v[0],b[0].v[0],1,0,0)
    crossing = False
    visits = 0
    while queue:
        low,_,x,y = heappop(queue)
        if low*best.den>best.num:
            break
        if x.count==y.count==1:
            if visits>=budget:
                return best,low,crossing,visits
            crossing |= best.visit(a[x.id],b[y.id],x.id,y.id)
            visits += 1
        elif x.count>=y.count:
            for c in x.children:
                push(c,y)
        else:
            for c in y.children:
                push(x,c)
    return best,None,crossing,visits

def interior(a,b,components,disjoint_boundaries):
    """Есть ли граница A внутри B? Ищем также строго внутреннюю точку обоих тел."""
    ambiguous = False
    for part in components:
        for index in (part[:1] if disjoint_boundaries else part[:64]):
            t = a[index]
            center = tuple(Q(sum(vals),3) for vals in zip(*t.v))
            state = locate(center,b)
            if state=="unknown":
                ambiguous = True
            if state!="inside":
                continue
            scale = max(abs(x) for x in t.normal)
            step = max(abs(x-y) for x,y in t.box)
            for power in (4,12,24,48,96):
                p = sub(center,mul(t.normal,Q(step,scale<<power)))
                if locate(p,a)==locate(p,b)=="inside":
                    return "inside",p,index
            ambiguous = True
    return ("unknown" if ambiguous else "outside"),None,None


def coordinates(p,den):
    return tuple(float(Q(x,den)) for x in p)


@lru_cache(maxsize=96)
def mesh_pair(first,pa,second,pb,budget):
    """Результат для записанной сетки. Поверхностный поиск не заменяет тест объёма."""
    va,ca = validate_mesh(first)
    vb,cb = validate_mesh(second)
    info = dict(topology=(va,vb),components=(len(ca),len(cb)),visits=0,
                g=None,b=None,gw=None,bw=None,relation="unknown",reason=None)
    if any(v not in ("valid","open") for v in (va,vb)):
        return dict(info,reason="invalid: "+va+"/"+vb)
    u,v = world(first,pa),world(second,pb)
    scale = max(scale_for(u),scale_for(v))
    u,v = scaled(u,scale),scaled(v,scale)
    a = [Triangle(u,f) for f in first.faces]
    b = [Triangle(v,f) for f in second.faces]
    best,low,crossing,visits = search(a,b,budget)
    p,q,d,i,j = best.witness
    witness = (coordinates(p,d*scale),coordinates(q,d*scale),i,j,"triangles")
    bounds = bracket(Q(best.num,best.den*scale**2))
    info.update(visits=visits,search_complete=low is None)
    if low is not None:
        bound = bracket(Q(low,scale**2))
        info.update(arithmetic=max(bound[1]-bound[0],bounds[1]-bounds[0]),reason="budget")
        bounds = bound[0],bounds[1]
    if "open" in (va,vb):
        return dict(info,b_surface=bounds,b_surfacew=witness,
                    reason=info["reason"] or "invalid: open volume")
    info.update(b=bounds,bw=witness)
    if crossing:
        # Отдельный строгий предикат, независимый от первого нулевого минимума.
        p,d,i,j,side,edge = best.transverse
        point = coordinates(p,d*scale)
        exact = tuple(str(Q(x,d*scale)) for x in p)
        return dict(info,g=(0,0),b=(0,0),gw=witness,relation="penetration",
                    reason=info["reason"] or "transverse",
                    proof=(point,i,j,side,edge,exact))
    if low is not None:
        return dict(info,g=(0,bounds[1]),gw=witness)
    if best.num==0:
        info.update(g=(0,0),gw=witness)
        if any(h==x or l==y for (l,h),(x,y) in zip(aabb(u),aabb(v))):
            return dict(info,relation="contact",reason="separating plane")
    uncertain = False
    for x,y,parts,flip in ((a,b,ca,False),(b,a,cb,True)):
        state,point,index = interior(x,y,parts,best.num>0)
        if state=="inside":
            z = coordinates(point,scale)
            return dict(info,relation="penetration",g=(0,0),reason="interior",
                        gw=(z,z,None,None,"common interior"),
                        seed=(1 if flip else 0,index))
        uncertain |= state=="unknown"
    if not best.num or uncertain:
        return dict(info,g=(0,bounds[1]),gw=witness,reason="unresolved topology")
    return dict(info,relation="separate",g=bounds,gw=witness)


def triangulate(ref,shape,n=32,phase_deg=0,diagonal=0):
    """Вписанные кольца со сквозным каналом либо сплошные торцы."""
    from math import tau,cos,sin,radians
    from .shapes import Cylinder,Tube,Box,Frustum,Profile
    require(type(diagonal) is int and diagonal in (0,1),"Диагональ")
    vertices,faces = [],[]
    def quad(i,j,k,l):
        faces.extend(((i,j,l),(j,k,l)) if diagonal else ((i,j,k),(i,k,l)))
    if type(shape) is Box:
        x,y,z = (h/2 for h in shape.size)
        vertices = [(i,j,k) for k in (-z,z) for i,j in ((-x,-y),(x,-y),(x,y),(-x,y))]
        for i in range(4):
            j = (i+1)%4
            quad(i,j,4+j,4+i)
        quad(3,2,1,0)
        quad(4,5,6,7)
        return Mesh(ref,tuple(vertices),tuple(faces))
    require(type(n) is int and 3<=n<=1024,"Число сторон")
    if isinstance(shape,Cylinder):
        levels = ((0,shape.radius),(shape.length,shape.radius))
    elif type(shape) is Frustum:
        levels = ((0,shape.bottom),(shape.length,shape.top))
    else:
        require(type(shape) is Profile,"Неподдерживаемая форма")
        levels = shape.stations
    require(all(r>0 for h,r in levels),"Вершина на оси не поддерживается")
    def ring(h,r):
        ids = tuple(range(len(vertices),len(vertices)+n))
        for i in range(n):
            angle = radians(phase_deg)+tau*i/n
            vertices.append((r*cos(angle),r*sin(angle),h))
        return ids
    def band(lo,hi):
        for i in range(n):
            j = (i+1)%n
            quad(lo[i],lo[j],hi[j],hi[i])
    def cap(indices):
        # Рекурсивное деление без общей вершины веера.
        if len(indices)>2:
            mid = len(indices)//2
            faces.append((indices[0],indices[mid],indices[-1]))
            cap(indices[:mid+1])
            cap(indices[mid:])
    rings = [ring(h,r) for h,r in levels]
    for lo,hi in zip(rings,rings[1:]):
        band(lo,hi)
    if type(shape) is Tube:
        inner0,inner1 = (ring(h,shape.inner) for h in (0,shape.length))
        band(inner1,inner0)
        band(rings[-1],inner1)
        band(inner0,rings[0])
    else:
        cap(rings[0][::-1])
        cap(rings[-1])
    return Mesh(ref,tuple(vertices),tuple(faces))


def mirror(mesh):
    return Mesh(mesh.ref,tuple((-x,y,z) for x,y,z in mesh.vertices),
                tuple((a,c,b) for a,b,c in mesh.faces))
