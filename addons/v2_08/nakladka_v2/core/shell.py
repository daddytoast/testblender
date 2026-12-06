"""Normal offset and plane intersections, in the anatomical frame (millimetres)."""
import numpy as np
from .calf_anatomy import basis16
from .calf_math import quads

def unit(v):
    size=np.linalg.norm(v,axis=-1,keepdims=True)
    if np.min(size)<=0:
        raise ValueError("Вырожденная касательная")
    return v/size


def normals(m,d,n,h=.02):
    # Derivative in physical depth: central in bulk, second-order one-sided at ends.
    length=m.length
    h=min(h,length/4)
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


def interior(model, rings, thickness):
    if not np.isfinite(thickness) or not 1.5 <= thickness <= 5:
        raise ValueError("Толщина должна быть от 1,5 до 5 мм.")
    depth = -rings[:, 0, 2]
    count = rings.shape[1]
    normal = normals(model, depth, count)
    center = model.values(depth)[:, 1:3].copy()
    if model.side == "left":
        center[:, 0] *= -1
    radius = np.linalg.norm(rings[:, :, :2] - center[:, None], axis=2)
    if radius.min() <= thickness:
        raise ValueError("Толщина достигает минимального радиуса сечения.")

    offset = rings - thickness * normal
    h = min(.02, model.length / 4)
    near = np.array([0, h, model.length - h, model.length])
    ends = model.rings(near, count) - thickness * normals(model, near, count)
    extra = 2 * thickness + .1
    path = np.concatenate(((offset[0] - extra * (ends[1] - ends[0]) / h)[None],
                           offset, (offset[-1] + extra * (ends[-1] - ends[-2]) / h)[None]))
    z = -path[:, :, 2]
    if np.any(np.diff(z, axis=0) <= 0) or z[0].max() > 0 or z[-1].min() < model.length:
        raise ValueError("Плоскость неоднозначно пересекает внутреннюю направляющую.")
    source = np.empty(rings.shape[:2])
    extended_depth = np.r_[depth[0] - extra, depth, depth[-1] + extra]
    inside = rings.copy()
    for j in range(count):
        for axis in (0, 1):
            inside[:, j, axis] = np.interp(depth, z[:, j], path[:, j, axis])
        source[:, j] = np.interp(depth, z[:, j], extended_depth)
    return inside, source, normal, center


def check_rings(outer, inner, center):
    """Check all serialized sections in physical coordinates before the mesh swap."""
    if not np.isfinite(inner).all() or np.max(abs(inner[:, :, 2] - outer[:, :, 2])) > .0002:
        raise ValueError("Ошибка координат внутренних колец.")
    vi = inner[:, :, :2] - center[:, None]
    vo = outer[:, :, :2] - center[:, None]
    def cross(a, b):
        return a[..., 0] * b[..., 1] - a[..., 1] * b[..., 0]
    for v in (vi, vo):
        following = np.roll(v, -1, axis=1)
        turn = np.arctan2(cross(v, following), (v * following).sum(axis=2))
        if turn.min() <= 0 or np.max(abs(turn.sum(axis=1) - 2*np.pi)) > 1e-5:
            raise ValueError("Угловой порядок точек кольца нарушен.")
    azimuth = (np.arctan2(vi[..., 1], vi[..., 0]) -
               np.arctan2(vo[:, 0, 1], vo[:, 0, 0])[:, None]) % (2*np.pi)
    j = np.floor(azimuth * vi.shape[1] / (2*np.pi)).astype(int) % vi.shape[1]
    row = np.arange(len(vi))[:, None]
    start = vo[row, j]
    if cross(vo[row, (j+1) % vi.shape[1]] - start, vi - start).min() <= 0:
        raise ValueError("Внутреннее кольцо выходит за наружный контур.")
    for i in (0, -1):
        a, b = vo[i], np.roll(vo[i], -1, axis=0)
        c, d = np.roll(vi[i], -1, axis=0), vi[i]
        if min(cross(b-a, c-a).min(), cross(c-a, d-a).min()) <= 0:
            raise ValueError("Торцевое кольцо сложилось при смещении.")
