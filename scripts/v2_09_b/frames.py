"""Правые локальные рамки. Столбцы, активные вращения, перенос в мм."""
from dataclasses import dataclass
from math import cos, sin, hypot, radians, isfinite

ROT_TOL = 1e-10
I = ((1, 0, 0), (0, 1, 0), (0, 0, 1))
Vec = tuple[float, float, float]


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def number(x):
    require(type(x) in (float, int) and abs(x) <= 1.7976931348623157e308
            and isfinite(x), "Ожидалось конечное число")
    return x


def vector(v):
    require(isinstance(v, (list, tuple)) and len(v) == 3, "Нужны три координаты")
    return tuple(number(x) for x in v)


def dot(a, b):
    return sum(x*y for x, y in zip(a, b, strict=True))


def cross(a, b):
    x, y, z = a
    u, v, w = b
    return y*w-z*v, z*u-x*w, x*v-y*u


def unit(v):
    v = vector(v)
    length = number(hypot(*v))
    require(length > 0, "Нулевая ось")
    return tuple(x/length for x in v)


def anatomical(x, y, depth, side):
    require(side in ("left", "right"), "Неизвестная сторона")
    return number(x) * (-1 if side == "left" else 1), number(y), -number(depth)


@dataclass(frozen=True)
class Pose:
    R: tuple[Vec, Vec, Vec] = I
    t: Vec = (0, 0, 0)

    def __post_init__(self):
        require(isinstance(self.R, (tuple, list)) and len(self.R) == 3, "Нужна матрица 3×3")
        rows = tuple(vector(v) for v in self.R)
        for i, a in enumerate(rows):
            for j, b in enumerate(rows):
                require(abs(dot(a, b)-I[i][j]) <= ROT_TOL, "Неортогональная матрица")
        require(abs(dot(rows[0], cross(rows[1], rows[2]))-1) <= ROT_TOL, "Неверный det")
        object.__setattr__(self, "R", rows)
        object.__setattr__(self, "t", vector(self.t))

    @classmethod
    def rotation(cls, axis, degrees, t=(0, 0, 0)):
        x, y, z = a = unit(axis)
        theta = radians(number(degrees))
        c, s = cos(theta), sin(theta)
        skew = ((0, -z, y), (z, 0, -x), (-y, x, 0))
        return cls(tuple(tuple(c*I[i][j]+(1-c)*a[i]*a[j]+s*skew[i][j]
                               for j in range(3)) for i in range(3)), t)

    def apply(self, p):
        v = vector(p)
        return tuple(number(dot(row, v)+x) for row, x in zip(self.R, self.t))

    def compose(self, other):
        return Pose(tuple(tuple(dot(row, col) for col in zip(*other.R))
                          for row in self.R), self.apply(other.t))

    def inverse(self):
        rows = tuple(zip(*self.R))
        return Pose(rows, tuple(-dot(row, self.t) for row in rows))
