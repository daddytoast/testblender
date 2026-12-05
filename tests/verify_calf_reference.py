"""Read the saved Blender meshes. Also build temporary resolution trials in memory."""
import sys
from pathlib import Path
import numpy as np
import bpy
import bmesh
from mathutils.bvhtree import BVHTree

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"scripts"))
from calf_math import ROOT, Surface, ANGLES, STEP, quads

OUT = ROOT / "renders/V2_02"


def components(adjacency):
    remaining = set(adjacency)
    sizes = []
    while remaining:
        stack = [remaining.pop()]
        size = 0
        while stack:
            v = stack.pop()
            size += 1
            new = remaining.intersection(adjacency[v])
            remaining.difference_update(new)
            stack.extend(new)
        sizes.append(size)
    return sizes


def inspect_topology(mesh):
    bm = bmesh.new()
    bm.from_mesh(mesh)
    adjacency = {v.index: [] for v in bm.verts}
    borders = {}
    for edge in bm.edges:
        a, b = [v.index for v in edge.verts]
        adjacency[a].append(b)
        adjacency[b].append(a)
        assert edge.is_manifold or edge.is_boundary
        if edge.is_boundary:
            borders.setdefault(a, []).append(b)
            borders.setdefault(b, []).append(a)
        else:
            assert edge.is_contiguous
    assert components(adjacency) == [len(mesh.vertices)]
    assert all(len(n)==2 for n in borders.values())
    loops = components(borders)
    assert sorted(loops) == [ANGLES, ANGLES]
    assert all(len(f.verts)==4 for f in bm.faces)
    assert all(f.normal.xy.dot(f.calc_center_median().xy)>0 for f in bm.faces)
    bm.free()
    mesh.calc_loop_triangles()
    faces = [tuple(t.vertices) for t in mesh.loop_triangles]
    assert min(t.area for t in mesh.loop_triangles) > 1e-8
    tree = BVHTree.FromPolygons([v.co for v in mesh.vertices], faces, all_triangles=True)
    intersections = [(a,b) for a,b in tree.overlap(tree)
                     if a<b and set(faces[a]).isdisjoint(faces[b])]
    assert not intersections, intersections[:5]
    print("topology OK", len(adjacency), len(mesh.polygons), loops)


def coords(mesh):
    xyz = np.empty(3*len(mesh.vertices), dtype=np.float32)
    mesh.vertices.foreach_get("co", xyz)
    return xyz.reshape(-1,3).astype(float)


def slices(mesh):
    """Exact length by horizontal slicing of loop triangles. Group by strip.
    Each cut segment is parallel to a horizontal triangle edge and its length
    varies linearly from zero to the length of that edge (or vice versa).
    """
    xyz = coords(mesh)
    mesh.calc_loop_triangles()
    idx = np.array([t.vertices[:] for t in mesh.loop_triangles])
    tri = xyz[idx]
    depth = -tri[:,:,2]
    levels = np.unique(depth)
    # Each horizontal cut segment is parallel to its triangle's base.
    # Prove positive angular traversal about the Z axis throughout the
    # strip. The signed determinant with the fixed base direction is linear
    # in height, so checking the base and apex also covers adjacent faces.
    # The first ring must wind once; continuity preserves that winding.
    first = xyz[-xyz[:,2]==levels[0],:2]
    theta = np.arctan2(first[:,1],first[:,0])
    assert abs(np.mod(np.roll(theta,-1)-theta,2*np.pi).sum()-2*np.pi)<1e-8
    starters = np.zeros(len(levels)-1)
    enders = starters.copy()
    for k in range(3):
        j = (k+1)%3
        mask = depth[:,k] == depth[:,j]
        assert np.all(depth[mask,k] != depth[mask,(j+1)%3])
        length = np.linalg.norm(tri[mask,k]-tri[mask,j],axis=1)
        strip = np.searchsorted(levels,depth[mask].min(1))
        assert np.all(levels[strip+1] == depth[mask].max(1))
        top = levels[strip] == depth[mask,k]
        direction = (tri[mask,j,:2]-tri[mask,k,:2])*np.where(top,-1,1)[:,None]
        for endpoint in (k,(j+1)%3):
            pos = tri[mask,endpoint,:2]
            assert np.all(pos[:,0]*direction[:,1]-pos[:,1]*direction[:,0] > 0)
        np.add.at(starters,strip[top],length[top])
        np.add.at(enders,strip[~top],length[~top])
    assert np.allclose(starters[1:], enders[:-1], atol=1e-8, rtol=0)
    return levels, np.r_[starters, enders[-1]]


def metrics(mesh, model):
    d, p = slices(mesh)
    # Maximum of |linear cut perimeter - cubic target| lies at an endpoint
    # or where both first derivatives coincide.
    candidates = list(d)
    for lo, hi, left, right in zip(d[:-1],d[1:],p[:-1],p[1:]):
        i = np.searchsorted(model.depth[1:-1],lo,side="right")
        _, b, c, e = model.poly
        slope = (right-left)/(hi-lo)
        for t in np.roots([3*e[i,0],2*c[i,0],b[i,0]-slope]):
            if np.isreal(t):
                z = t.real+model.depth[i]
                if lo < z < hi:
                    candidates.append(z)
    err = max(abs(np.interp(candidates,d,p)-model.values(candidates)[:,0]))
    assert d[0] == 0 and abs(d[-1]-350) <= 0.1 and err < 0.5
    return d, p, err


def svg(name, width, height, body):
    (OUT/name).write_text(f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}"><rect width="100%" height="100%" fill="white"/><g font-family="sans-serif" fill="#192932">'+''.join(body)+'</g></svg>',encoding='utf-8')


def points(xy):
    return " ".join(f"{x:.2f},{y:.2f}" for x,y in xy)


def plates(method, mesh, model, levels):
    xyz = coords(mesh)
    rings = [xyz[-xyz[:,2]==d] for d in levels]
    body = ['<text x="20" y="24">Сечения сверху · +Y вверх · +X вправо · единый масштаб</text>']
    for i,d in enumerate(model.depth):
        xy = xyz[-xyz[:,2]==d,:2]
        x, y = 115+220*(i%3), 145+230*(i//3)
        path = points(xy*[1.45,-1.45]+[x,y])
        body.append(f'<path d="M{x-90} {y}h180 M{x} {y-90}v180" stroke="#ddd"/><polygon points="{path}" fill="none" stroke="#284c66" stroke-width="2"/><text x="{x-48}" y="{y+108}">d = {d:g} мм</text>')
    svg(method+"_sections.svg",670,495,body)
    # Orthographic front-oblique projection. Draw back-to-front opaque quads.
    view = np.array([1.,1.,0.])/np.sqrt(2)
    projected = np.column_stack(((xyz[:,1]-xyz[:,0])/np.sqrt(2)*2.5+230,32-xyz[:,2]*2.5))
    ids = np.array([p.vertices[:] for p in mesh.polygons])
    order = np.argsort((xyz@view)[ids].mean(1))
    body = [f'<polygon points="{points(projected[ids[i]])}" fill="#f3f5f6" stroke="#344653" stroke-width=".45"/>' for i in order]
    svg(method+"_mesh.svg",460,940,body)
    bounds = np.array([[r[:,0].min(),r[:,0].max(),r[:,1].min(),r[:,1].max()] for r in rings])
    for name,y in zip(["xmin","xmax","ymin","ymax"],bounds.T):
        turns = np.flatnonzero(np.diff(np.sign(np.diff(y))))+1
        print(name,"turns",list(zip(levels[turns].tolist(),y[turns].round(4).tolist())))
    d1 = np.gradient(bounds,levels,axis=0,edge_order=2)
    k = np.gradient(d1,levels,axis=0,edge_order=2)/(1+d1**2)**1.5
    colors = ["#174c77","#18876a","#a84024","#724aa0"]
    body = ['<text x="45" y="22">Границы сетки, мм (верх) · кривизна, 1/мм (низ)</text>']
    for baseline,scale,ys,ticks in [(150,1.5,bounds,[-60,0,60]),(385,10000,k,[-.01,0,.01])]:
        for tick in ticks:
            y = baseline-scale*tick
            body.append(f'<path d="M65 {y}h560" stroke="#ddd"/><text x="12" y="{y}">{tick}</text>')
        for curve,color in zip(ys.T,colors):
            path = points(np.column_stack((65+1.6*levels,baseline-scale*curve)))
            body.append(f'<polyline points="{path}" fill="none" stroke="{color}" stroke-width="1.7"/>')
    for i,(name,color) in enumerate(zip(["X min","X max","Y min","Y max"],colors)):
        body.append(f'<text x="{70+95*i}" y="530" fill="{color}">{name}</text>')
    body.append('<text x="65" y="504">0</text><text x="310" y="504">Глубина, мм</text><text x="600" y="504">350</text>')
    svg(method+"_curvature.svg",680,550,body)


def verify():
    assert bpy.app.version == (5,1,2)
    scene = bpy.context.scene
    assert scene.unit_settings.system == "METRIC" and abs(scene.unit_settings.scale_length*1000-1)<1e-6
    refs = []
    for method in "AB":
        model = Surface(method)
        obj = bpy.data.objects[method+" — правая голень"]
        assert obj.matrix_world.is_identity and not obj.modifiers
        mesh = obj.data
        inspect_topology(mesh)
        depth, perim, err = metrics(mesh,model)
        peak = perim.argmax()
        assert abs(perim[peak]-360)<=0.5 and abs(perim[-1]-220)<=0.5
        print(method,"base peak", depth[peak], perim[peak], "all-depth worst error",err,
              "reference cuts", np.interp(model.depth,depth,perim).tolist())
        print("peak depth tolerance", "PASS" if abs(depth[peak]-105)<=1 else "FAIL")
        xyz = coords(mesh)
        refs.append(xyz[np.isin(-xyz[:,2],model.depth)])
        plates(method,mesh,model,depth)
        errors = []
        for step,n in [(STEP,2*ANGLES),(STEP/2,ANGLES),(STEP/2,2*ANGLES)]:
            rings = model.grid(step,n)
            trial = bpy.data.meshes.new("resolution trial")
            trial.from_pydata(rings.reshape(-1,3).tolist(),[],quads(*rings.shape[:2]))
            trial.update()
            d,p,error = metrics(trial,model)
            errors.append(error)
            print("trial",step,n,error,"peak",d[p.argmax()],p.max())
            bpy.data.meshes.remove(trial)
        assert errors[-1] < err
    assert np.allclose(refs[0],refs[1],atol=1e-7,rtol=0)


if __name__ == "__main__":
    verify()
