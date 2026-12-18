"""Read-only Blender boundary. Canonical strings are immutable snapshots."""
import bpy
import numpy as np
from dataclasses import asdict
from .snapshot import encode, digest
from .frames import Pose, require, number
from .records import check_ref
from .codec import parse, _decode
from .mesh4 import Mesh, LIMIT_MM

VERSION = "2.09-B.5/1 reader/1"


def units(system, scale):
    require(system in ("NONE", "METRIC") and number(scale) > 0, "units")
    return number(1000 * scale) if system == "METRIC" else 1000


def linear(m):
    a = np.asarray(m, dtype=float)
    require(a.shape == (3, 3) and np.isfinite(a).all(), "matrix")
    s = np.linalg.svd(a, compute_uv=False)
    require(s[-1] > 0 and s[0] / s[-1] <= 1e8, "ill-conditioned")
    d = number(float(np.linalg.det(a)))
    require(d != 0, "singular")
    return d


def arrays(data):
    data.calc_loop_triangles()
    attrs = {}
    for key, domain, kind in (("shell_region","FACE","INT"),
                              ("source_depth_mm","POINT","FLOAT"),
                              ("outer_normal_anatomical","POINT","FLOAT_VECTOR")):
        attr = data.attributes.get(key)
        if attr:
            require((attr.domain,attr.data_type) == (domain,kind), "attribute type")
            attrs[key] = [tuple(x.vector) if kind=="FLOAT_VECTOR" else x.value for x in attr.data]
    return dict(vertices=[tuple(v.co) for v in data.vertices],
                polygons=[tuple(p.vertices) for p in data.polygons],
                triangles=[tuple(t.vertices) for t in data.loop_triangles],
                polygon_index=[t.polygon_index for t in data.loop_triangles], attrs=attrs)


def affine(m):
    require(len(m)==4 and list(m[-1])==[0,0,0,1] and
            all(len(row)==4 and all(number(v)==v for v in row) for row in m), "affine")
    a = np.asarray(m)
    return a[:3,:3], a[:3,3], linear(a[:3,:3])


def topology(a):
    require(set(a)=={"vertices","polygons","triangles","polygon_index","attrs"}, "array schema")
    n = len(a["vertices"])
    v = np.asarray(a["vertices"],dtype=float)
    require(n and v.shape==(n,3) and np.isfinite(v).all() and
            all(type(x) is float for p in a["vertices"] for x in p), "vertices")
    polys, faces, indices = a["polygons"], a["triangles"], a["polygon_index"]
    require(faces and len(faces)==len(indices), "triangle count")
    groups = [[] for _ in polys]
    for f, i in zip(faces,indices):
        require(type(i) is int and 0<=i<len(polys) and len(f)==len(set(f))==3
                and all(type(j) is int and j in polys[i] for j in f), "polygon index")
        groups[i].append(f)
    for p, group in zip(polys,groups):
        require(len(p)==len(set(p))==len(group)+2 and group and
                all(type(j) is int and 0<=j<n for j in p), "polygon")
        # Oriented boundary of the triangulation must equal the polygon.
        edges = set()
        for f in group:
            for x,y in zip(f,f[1:]+f[:1]):
                if (y,x) in edges:
                    edges.remove((y,x))
                else:
                    require((x,y) not in edges, "duplicate edge")
                    edges.add((x,y))
        require(edges==set(zip(p,p[1:]+p[:1])), "winding")
    for key,data in a["attrs"].items():
        if key=="shell_region":
            require(len(data)==len(polys) and all(type(x) is int and x in range(4) for x in data),
                    "region")
        else:
            require(len(data)==n and key in ("source_depth_mm","outer_normal_anatomical"), "POINT")
            shape = (n,) if key=="source_depth_mm" else (n,3)
            require(np.shape(data)==shape and all(type(x) is float for x in
                    (data if len(shape)==1 else (c for p in data for c in p))), "POINT values")
    f = np.asarray(faces)
    e = np.vstack((f[:,[0,1]],f[:,[1,2]],f[:,[2,0]]))
    ids = e[:,0]*n + e[:,1]
    require(len(np.unique(ids))==len(ids), "duplicate oriented edge")
    closed = np.array_equal(np.sort(ids),np.sort(e[:,1]*n+e[:,0]))
    return v, f, bool(closed)


def derive(d):
    require(set(d)==set("scene owner mesh parent world_BU system scale basis_BU state source "
                        "side kind L outer_count thickness_mm raw evaluated".split()), "schema")
    for key,ns in (("scene","scene"),("owner","inst"),("mesh","mesh")):
        check_ref(tuple(d[key]),ns)
    require(d["mesh"]==["mesh:"+d["owner"][0][5:],d["owner"][1]],"mesh Ref")
    require(d["kind"] in ("positive","V208","study","shell","unknown") and
            d["side"] in ("left","right",None) and all(type(d[x]) is str and d[x].strip()
            for x in ("source","state")), "provenance")
    seen = {d["owner"][0]}
    for ref,m in d["parent"]:
        check_ref(tuple(ref),"inst")
        require(ref[0] not in seen, "parent cycle")
        seen.add(ref[0])
        affine(m)
    k = units(d["system"],d["scale"])
    basis = _decode(Pose,d["basis_BU"])
    M,t,det = affine(d["world_BU"])
    a = d["raw"]
    v,f,closed = topology(a)
    xyz = k*((v@M.T + (t-np.asarray(basis.t)))@np.asarray(basis.R))
    require(np.max(np.abs(xyz))<=LIMIT_MM, "domain")
    n,h,L = d["outer_count"],d["thickness_mm"],d["L"]
    require(n is None or type(n) is int and 2*n==len(v), "outer_count")
    require(h is None or number(h)>0, "thickness")
    parity = None
    if L is not None:
        require(len(L)==9 and all(number(x)==x for x in L), "L")
        parity = linear(M@np.asarray(L).reshape(3,3))
    attrs = a["attrs"]
    labels = attrs.get("shell_region")
    reasons = []
    if d["kind"] in ("V208","shell","study") and (not labels or set(labels)!=set(range(4))):
        reasons.append("unmapped shell")
    if d["kind"]=="V208" and (None in (n,h,parity,d["side"]) or len(attrs)!=3):
        reasons.append("missing V208 metadata")
    reverse = False
    if d["kind"]=="V208":
        if parity is None or parity<=0:
            reasons.append("unproved M L parity")
    elif det<0:
        if d["kind"] in ("positive","shell") and L is None and closed:
            reverse = True
        else:
            reasons.append("unproved mirror")
    if d["kind"]=="unknown":
        reasons.append("unknown source orientation")
    if reverse:
        f = f[:,[0,2,1]]
    x,y,z = (xyz[f]-xyz[0]).transpose(1,0,2)
    vol = float(np.sum(x*np.cross(y,z))/6) if closed else None
    if closed and vol<=0:
        reasons.append("nonpositive volume")
    if d["evaluated"] is not None:
        topology(d["evaluated"])
        reasons.append("evaluated correspondence unknown")
    proof = dict(k_mm_BU=k,unit_basis="legacy NONE" if d["system"]=="NONE" else "METRIC",
                 determinant=det,det_ML=parity,closed_edges=closed,signed_mm3=vol,
                 winding="positive local, reflected 021" if reverse else "original 012",
                 raw_sha=digest(a),evaluated_sha=digest(d["evaluated"] or a),
                 triangles_sha=digest((a["triangles"],a["polygon_index"])),
                 mm_sha=digest((xyz.tolist(),f.tolist())),unknown=reasons)
    return proof,xyz,f


def read(obj, key, *, scene=("scene:lab",1), basis=Pose(), kind="unknown",
         source="unverified", state="fixed", side=None, revision=1):
    context = bpy.context
    require(obj.type=="MESH" and obj in context.scene.objects[:], "scene object")
    require(obj.get("b5_id",key)==key,"object Ref")
    dg = context.evaluated_depsgraph_get()
    data = obj.data
    raw = arrays(data)
    other = obj.evaluated_get(dg)
    try:
        evaluated = arrays(other.to_mesh(preserve_all_data_layers=True,depsgraph=dg))
    finally:
        other.to_mesh_clear()
    def matrix(o):
        return [tuple(row) for row in o.matrix_world]
    chain = []
    p = obj.parent
    while p:
        chain.append((("inst:"+p["b5_id"],p["revision"]),matrix(p)))
        p = p.parent
    u = context.scene.unit_settings
    L = data.get("shell_local_from_mm")
    d = dict(scene=scene,owner=("inst:"+key,revision),mesh=("mesh:"+key,revision),
             parent=chain,world_BU=matrix(obj),system=u.system,scale=u.scale_length,
             basis_BU=asdict(basis),side=side,state=state,kind=kind,source=source,
             L=list(L) if L is not None else None,outer_count=data.get("outer_count"),
             thickness_mm=data.get("thickness_mm",obj.get("thickness_mm")),raw=raw,
             evaluated=None if evaluated==raw else evaluated)
    return pack(parse(encode(d)))


def pack(d):
    proof,_,_ = derive(d)
    return encode(dict(version=VERSION,inputs=d,proof=proof,sha256=digest((VERSION,d,proof))))


def unpack(text):
    doc = parse(text)
    require(type(doc) is dict and "inputs" in doc and pack(doc["inputs"])==text, "reader SHA/schema")
    return doc


def mesh(text,region=None):
    doc = parse(text)
    d = doc["inputs"]
    proof,xyz,f = derive(d)
    require(text==encode(dict(version=VERSION,inputs=d,proof=proof,sha256=digest((VERSION,d,proof))))
            and not proof["unknown"], "unknown displayed geometry or digest")
    ids = np.arange(len(f))
    ref = tuple(d["mesh"])
    if region is not None:
        a = d["raw"]
        require(type(region) is int and region in range(4) and "shell_region" in a["attrs"], "region")
        ids = ids[np.asarray(a["attrs"]["shell_region"])[a["polygon_index"]]==region]
        ref = (ref[0]+".r"+str(region),ref[1])
    return Mesh(ref,tuple(map(tuple,xyz.tolist())),tuple(map(tuple,f[ids].tolist()))),tuple(ids.tolist())

