"""Numerical checks and diagnostics in the Blender Python runtime."""
import sys
from pathlib import Path
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"scripts"))
from calf_math import Surface, angular, segment_coefficients


def critical_points(model, column):
    _, b, c, e = model.poly
    points = list(model.depth)
    for i, h in enumerate(np.diff(model.depth)):
        for t in np.roots([3*e[i,column], 2*c[i,column], b[i,column]]):
            if np.isreal(t) and 0 < t.real < h:
                points.append(model.depth[i]+t.real)
    return np.array(sorted(points))


def turns(values):
    slope = np.sign(np.diff(values))
    idx = np.flatnonzero(slope)
    return idx[1:][slope[idx[1:]] != slope[idx[:-1]]]


def test_model(method):
    m = Surface(method)
    assert np.allclose(m.values(m.depth), m.data, rtol=0, atol=1e-11)
    theta = np.arange(93)*0.074
    for derivative in range(3):
        assert np.max(abs(angular(theta, derivative)-angular(theta+2*np.pi, derivative))) < 1e-12
        assert np.max(abs(angular([-1e-9], derivative)-angular([1e-9], derivative))) < 2e-8
    # Circle with known radius, independently of reference coefficients.
    circle = Surface(method)
    constant = np.tile([2*np.pi*40, 0, 0]+[1]*8, (6, 1))
    circle.poly = segment_coefficients(circle.depth, constant, method)
    assert np.max(abs(np.linalg.norm(circle.rings([0,105,250,350])[:,:,:2],axis=2)-40)) < 1e-10
    minima = [m.values(critical_points(m,j))[:,j].min() for j in range(3,11)]
    assert min(minima) > 0
    d = critical_points(m, 0)
    perim = m.values(d)[:,0]
    assert perim.min() > 0
    depth = np.arange(0,350.01,0.25)
    rings = m.rings(depth, 256)
    # Independent perimeter estimate using chords, including intermediate heights.
    chords = np.linalg.norm(np.roll(rings,-1,axis=1)-rings,axis=2).sum(axis=1)
    err = max(abs(chords-m.values(depth)[:,0]))
    assert err < 0.05
    # Curvature vector along constant-angle lines: distance-parametrised second
    # difference from each side. Compare normal components at the common knot.
    jumps = []
    for z in m.depth[1:-1]:
        h = 0.01
        pts = m.rings(z+h*np.arange(-3,4), 96)
        tangent = (pts[4]-pts[2])/(2*h)
        speed = np.linalg.norm(tangent, axis=1)
        tangent /= speed[:,None]
        acc_left = (2*pts[3]-5*pts[2]+4*pts[1]-pts[0])/h**2
        acc_right = (2*pts[3]-5*pts[4]+4*pts[5]-pts[6])/h**2
        diff = acc_left-acc_right
        normal = diff - np.sum(diff*tangent,axis=1)[:,None]*tangent
        jumps.append(np.max(np.linalg.norm(normal,axis=1)/speed**2))
    bounds = [rings[:,:,0].min(1),rings[:,:,0].max(1),rings[:,:,1].min(1),rings[:,:,1].max(1)]
    print(method, "min_weight", min(minima), "peak", d[perim.argmax()], max(perim),
          "chord_error", err, "curvature_jumps", [round(k,8) for k in jumps],
          "silhouette_turn_depths", [depth[turns(curve)].tolist() for curve in bounds])
    print("C extrema candidates", list(zip(d.tolist(),perim.tolist())))


if __name__ == "__main__":
    for method in "AB":
        test_model(method)
