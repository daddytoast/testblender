"""Аналитические локальные тела. Границы включены. Проекции без дискретизации."""
from dataclasses import dataclass
from math import hypot, pi
from .frames import Pose, dot, number, require, vector


def positive(*values):
    require(all(number(x) > 0 for x in values), "Размер должен быть положительным")


@dataclass(frozen=True)
class Cylinder:
    radius: float
    length: float

    def __post_init__(self):
        positive(self.radius, self.length)

    def volume(self):
        return pi*self.radius**2*self.length

    def contains(self, point):
        x, y, z = vector(point)
        return 0 <= z <= self.length and hypot(x, y) <= self.radius

    def support(self, v):
        x, y, z = vector(v)
        return self.radius*hypot(x, y) + max(0, self.length*z)


@dataclass(frozen=True)
class Tube(Cylinder):
    inner: float
    basis: str

    def __post_init__(self):
        super().__post_init__()
        require(0 < number(self.inner) < self.radius, "Неверный канал")
        require(self.basis in ("synthetic", "verified"), "Неизвестная полость")

    def volume(self):
        return pi*(self.radius**2-self.inner**2)*self.length

    def contains(self, point):
        return super().contains(point) and hypot(*point[:2]) >= self.inner


@dataclass(frozen=True)
class Box:
    size: tuple[float, float, float]

    def __post_init__(self):
        object.__setattr__(self, "size", vector(self.size))
        positive(*self.size)

    def volume(self):
        x, y, z = self.size
        return x*y*z

    def support(self, v):
        return sum(abs(x)*b/2 for x, b in zip(vector(v), self.size))


@dataclass(frozen=True)
class Frustum:
    bottom: float
    top: float
    length: float

    def __post_init__(self):
        positive(self.length)
        require(min(number(self.bottom), number(self.top)) >= 0
                and self.bottom+self.top > 0, "Недопустимые радиусы")

    def volume(self):
        a, b = self.bottom, self.top
        return pi*self.length*(a*a+a*b+b*b)/3

    def support(self, v):
        x, y, z = vector(v)
        r = hypot(x, y)
        return max(self.bottom*r, self.top*r+self.length*z)


@dataclass(frozen=True)
class Profile:
    stations: tuple[tuple[float, float], ...]

    def __post_init__(self):
        pairs = tuple((number(z), number(r)) for z, r in self.stations)
        require(len(pairs) >= 2, "Недостаточно сечений")
        for (z, r), (h, s) in zip(pairs, pairs[1:]):
            Frustum(r, s, h-z)
        object.__setattr__(self, "stations", pairs)

    def volume(self):
        return sum(Frustum(r, s, h-z).volume()
                   for (z, r), (h, s) in zip(self.stations, self.stations[1:]))

    def support(self, v):
        x, y, z = vector(v)
        return max(r*hypot(x, y)+h*z for h, r in self.stations)


Shape = Cylinder | Tube | Box | Frustum | Profile


@dataclass(frozen=True)
class Part:
    shape: Shape
    pose: Pose = Pose()

    def __post_init__(self):
        require(isinstance(self.shape, Shape) and isinstance(self.pose, Pose), "Неверная часть")

    def support(self, v):
        v = vector(v)
        local = tuple(dot(v, col) for col in zip(*self.pose.R))
        return number(dot(v, self.pose.t)+self.shape.support(local))


def bounds(parts):
    """Точный AABB объединения заданных примитивов. Объёмы частей не складываются."""
    parts = tuple(parts)
    require(parts and all(isinstance(p, Part) for p in parts), "Пустая композиция")
    axes = Pose().R
    return tuple((-max(p.support(tuple(-x for x in v)) for p in parts),
                  max(p.support(v) for p in parts)) for v in axes)
