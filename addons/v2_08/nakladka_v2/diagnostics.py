"""Diagnostics of the actual base mesh, in physical millimetres."""
import bmesh
import numpy as np
from mathutils.bvhtree import BVHTree
from .core.shell import shell_faces, unit
from .core.calf_math import ANGLES


def require(condition, message):
    if not condition:
        raise ValueError(message)


def physical_points(obj, scene):
    mesh = obj.data
    xyz = np.empty(3 * len(mesh.vertices), dtype="f")
    mesh.vertices.foreach_get("co", xyz)
    units = scene.unit_settings
    scale = 1000 * (units.scale_length if units.system != "NONE" else 1.)
    matrix = np.asarray(obj.matrix_world.to_3x3())
    # Remove rigid rotation only. Preserve all physical distances, including
    # scaling applied after the last build. Origin translation cancels.
    frame = matrix @ np.array(mesh["shell_local_from_mm"]).reshape(3, 3)
    u, s, vt = np.linalg.svd(frame)
    require(s.min() > 0 and np.linalg.det(u @ vt) > 0,
            "Масштаб нулевой или изменил ориентацию. Обновите форму.")
    return xyz.reshape(-1, 3).astype(float) @ matrix.T @ (u @ vt) * scale


def tree(x, faces):
    return BVHTree.FromPolygons(x.tolist(), faces.tolist(), all_triangles=True)


def inspect(obj, scene):
    mesh = obj.data
    k = mesh.get("outer_count", 0)
    n = ANGLES
    t = mesh.get("thickness_mm", 0.)
    require(t and k >= 2*n and k % n == 0 and len(mesh.vertices) == 2*k,
            "Выберите построенную оболочку с исходной структурой колец.")
    expected = shell_faces(k//n, n)
    require(len(mesh.loops) == expected.size and len(mesh.polygons) == len(expected)
            and all(len(p.vertices) == 4 for p in mesh.polygons), "Структура четырёхугольников изменена.")
    ids = np.empty(expected.size, dtype="i")
    mesh.loops.foreach_get("vertex_index", ids)
    require(np.array_equal(ids, expected.ravel()), "Нарушена связность стенок или торцов.")
    regions = mesh.attributes.get("shell_region")
    require(regions and regions.domain == "FACE" and regions.data_type == "INT", "Нет разметки областей оболочки.")
    labels = np.empty(len(expected), dtype="i")
    regions.data.foreach_get("value", labels)
    require(np.array_equal(labels, np.repeat([0,1,2,3], [k-n,k-n,n,n])), "Нарушены метки граней.")
    x = physical_points(obj, scene)
    require(np.isfinite(x).all(), "Обнаружены неконечные координаты.")
    for ring in (np.r_[0:n,k:k+n], np.r_[k-n:k,2*k-n:2*k]):
        require(np.ptp(x[ring, 2]) < .001, "Торец отклоняется от плоскости. Обновите форму.")
    bm = bmesh.new()
    try:
        bm.from_mesh(mesh)
        for v in bm.verts:
            v.co = x[v.index]
        require(all(e.is_manifold and e.is_contiguous for e in bm.edges)
                and all(v.is_manifold for v in bm.verts), "Обнаружен дефект связности сетки.")
        volume = bm.calc_volume(signed=True)
        require(volume > 0, "Знаковый объём материала неположителен.")
    finally:
        bm.free()
    mesh.calc_loop_triangles()
    tri = np.empty(3 * len(mesh.loop_triangles), dtype="i")
    mesh.loop_triangles.foreach_get("vertices", tri)
    tri = tri.reshape(-1, 3)
    r = x[tri]
    normal = np.cross(r[:,1]-r[:,0], r[:,2]-r[:,0])
    area = np.linalg.norm(normal, axis=1)
    require(area.min() > 1e-8, "Вырожденная грань.")
    outer, inner = tri.max(1) < k, tri.min(1) >= k
    radial = (r.mean(1)[:,:2] * normal[:,:2]).sum(1)
    require(radial[outer].min() > 0 and radial[inner].max() < 0, "Неверная ориентация стенки.")
    # All triangles incident at each vertex must form a locally injective fan.
    vertex_normal = np.zeros_like(x)
    for j in range(3):
        np.add.at(vertex_normal, tri[:,j], normal / area[:,None])
    vertex_normal = unit(vertex_normal)
    winding = np.zeros(len(x))
    for j in range(3):
        axis = vertex_normal[tri[:,j]]
        a, b = r[:,(j+1)%3]-r[:,j], r[:,(j+2)%3]-r[:,j]
        cross = (normal*axis).sum(1)
        require(cross.min() > 0, "Соседние треугольники образуют складку.")
        dot = (a*b).sum(1) - (a*axis).sum(1)*(b*axis).sum(1)
        np.add.at(winding, tri[:,j], np.arctan2(cross, dot))
    require(np.max(abs(winding - 2*np.pi)) < 1e-5, "Перекрываются соседние грани.")
    bvh = tree(x, tri)
    pairs = np.asarray(bvh.overlap(bvh), dtype=int).reshape(-1,2)
    pairs = pairs[pairs[:,0] < pairs[:,1]]
    for chunk in range(0,len(pairs),50000):
        a,b = pairs[chunk:chunk+50000].T
        require(np.any(tri[a,:,None] == tri[b,None,:], axis=(1,2)).all(), "Самопересечение поверхности.")
    require(bvh.ray_cast((0,0,x[:,2].max()+10),(0,0,-1))[0] is None, "Перекрыта осевая линия полости.")
    walls = [tri[outer], tri[inner]]
    trees = [tree(x, wall) for wall in walls]
    require(not trees[0].overlap(trees[1]), "Пересечение внутренней и наружной стенок.")
    values = []
    for side, wall in enumerate(walls):
        raw = normal[inner if side else outer]
        vn = np.zeros_like(x)
        for j in range(3):
            np.add.at(vn, wall[:,j], raw)
        vertices = np.arange(k).reshape(-1,n)[::3,::3].ravel()+side*k
        ids = np.vstack((np.repeat(vertices[:,None],3,axis=1), wall[::19]))
        p = x[ids].mean(1)
        body = np.minimum(x[:,2].max()-p[:,2],p[:,2]-x[:,2].min()) >= 2*t
        require(body.any(), "Основная стенка слишком коротка для независимого измерения.")
        points = p[body]
        directions = -unit(vn[ids[body]].mean(1))
        other = trees[1-side]
        nearest = np.array([other.find_nearest(pt)[3] for pt in points])
        ray = np.array([other.ray_cast(pt,v)[3] for pt,v in zip(points,directions)], dtype=float)
        for i in np.flatnonzero(~np.isfinite(ray)):
            ray[i] = direct_ray(points[i],directions[i],x[walls[1-side]])
        require(np.isfinite(ray).all(), "Луч основной стенки пропустил противоположную поверхность.")
        values.extend((nearest,ray))
    return float(min(a.min() for a in values)), float(max(a.max() for a in values)), float(volume)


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
