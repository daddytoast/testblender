"""Fixed right calf. Lengths in mm, depths increase down from the knee."""
import json
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
TABLE = ROOT / "data/calf_reference_v01.json"
ANGLES = 96
STEP = 2.5


def angular(theta, derivative=0):
    """Periodic cardinal cubic basis or its first / second angular derivative."""
    u = np.asarray(theta) * (4 / np.pi)
    j = np.floor(u).astype(int)
    t = u - j
    if derivative == 0:
        terms = [(1-t)**3, 3*t**3-6*t*t+4, -3*t**3+3*t*t+3*t+1, t**3]
    elif derivative == 1:
        terms = [-3*(1-t)**2, 9*t*t-12*t, -9*t*t+6*t+3, 3*t*t]
    elif derivative == 2:
        terms = [6*(1-t), 18*t-12, 6-18*t, 6*t]
    else:
        raise ValueError("derivative must be 0, 1 or 2")
    basis = np.zeros((u.size, 8))
    for offset, term in enumerate(terms, -1):
        basis[np.arange(u.size), (j+offset) % 8] = term / 6 * (4/np.pi)**derivative
    return basis


def end_slope(h, k, a, b):
    slope = ((2*h+k)*a-h*b)/(h+k)
    slope = np.where(np.sign(slope) == np.sign(a), slope, 0)
    return np.where((a*b <= 0) & (abs(slope) > 3*abs(a)), 3*a, slope)


def segment_coefficients(x, y, method):
    """Local power coefficients for vector data on nonuniform knots."""
    h = np.diff(x)
    delta = np.diff(y, axis=0)/h[:, None]
    if method == "B":
        matrix = np.eye(len(x))
        rhs = np.zeros_like(y)
        for i in range(1, len(x)-1):
            matrix[i, i-1:i+2] = [h[i-1], 2*(h[i-1]+h[i]), h[i]]
            rhs[i] = 6*(delta[i]-delta[i-1])
        second = np.linalg.solve(matrix, rhs)
        b = delta - h[:, None]*(2*second[:-1]+second[1:])/6
        return y[:-1], b, second[:-1]/2, np.diff(second, axis=0)/(6*h[:, None])
    if method != "A":
        raise ValueError(method)
    slopes = np.zeros_like(y)
    slopes[0] = end_slope(h[0], h[1], delta[0], delta[1])
    slopes[-1] = end_slope(h[-1], h[-2], delta[-1], delta[-2])
    for i in range(1, len(x)-1):
        left, right = delta[i-1], delta[i]
        same = left*right > 0
        w1, w2 = 2*h[i]+h[i-1], h[i]+2*h[i-1]
        slopes[i, same] = (w1+w2)/(w1/left[same]+w2/right[same])
    b = slopes[:-1]
    return (y[:-1], b, (3*delta-2*b-slopes[1:])/h[:, None],
            (b+slopes[1:]-2*delta)/h[:, None]**2)


class Surface:
    def __init__(self, method):
        rows = json.loads(TABLE.read_text(encoding="utf-8"))["levels"]
        self.depth = np.array([r[0] for r in rows], dtype=float)
        self.data = np.array([r[1:4]+r[4] for r in rows], dtype=float)
        if (self.data.shape != (6, 11) or np.any(np.diff(self.depth) <= 0)
                or np.any(self.data[:, 3:] <= 0) or np.any(self.data[:, 0] <= 0)):
            raise ValueError("Invalid reference sections")
        self.poly = segment_coefficients(self.depth, self.data, method)
        # Gauss-Legendre on each of the eight polynomial arcs.
        nodes, weights = np.polynomial.legendre.leggauss(12)
        theta = ((np.arange(8)[:, None]+(nodes+1)/2)*np.pi/4).ravel()
        self.quad = angular(theta), angular(theta, 1), np.tile(weights*np.pi/8, 8)

    def values(self, depth):
        d = np.atleast_1d(depth)
        if np.any((d < self.depth[0]) | (d > self.depth[-1])):
            raise ValueError("Depth outside reference")
        i = np.searchsorted(self.depth[1:-1], d, side="right")
        t = (d-self.depth[i])[:, None]
        a, b, c, e = self.poly
        return a[i]+t*(b[i]+t*(c[i]+t*e[i]))

    def rings(self, depths, n=ANGLES):
        values = self.values(depths)
        w = values[:, 3:]
        if np.any(w <= 0) or np.any(values[:, 0] <= 0):
            raise ValueError("Nonpositive spline value")
        basis, deriv, weights = self.quad
        length = np.hypot(w @ basis.T, w @ deriv.T) @ weights
        theta = np.arange(n)*2*np.pi/n
        radius = (w @ angular(theta).T)*(values[:, :1]/length[:, None])
        xy = values[:, None, 1:3]+radius[:, :, None]*np.stack((np.cos(theta), np.sin(theta)), axis=1)
        return np.concatenate([xy, np.broadcast_to(-np.asarray(depths)[:, None, None], radius.shape+(1,))], axis=2)

    def grid(self, step=STEP, n=ANGLES):
        depths = np.concatenate([np.linspace(a, b, int(np.ceil((b-a)/step)), endpoint=False)
                                 for a, b in zip(self.depth[:-1], self.depth[1:])] + [self.depth[-1:]])
        return self.rings(depths, n)


def quads(levels, n):
    return [(i*n+j, (i+1)*n+j, (i+1)*n+(j+1)%n, i*n+(j+1)%n)
            for i in range(levels-1) for j in range(n)]
