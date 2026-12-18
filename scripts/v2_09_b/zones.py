"""Открытые участки по локальной оси трубки до проверки иных препятствий."""
from dataclasses import dataclass
from .frames import number, require

Interval = tuple[float, float]


@dataclass(frozen=True)
class Cut:
    id: str
    zone: str
    interval: Interval | None

    def __post_init__(self):
        require(type(self.id) is str and self.id.strip() and self.id != "insertion"
                and self.zone in ("A", "B"), "Метка исключения")
        if self.interval is not None:
            require(type(self.interval) is tuple and len(self.interval) == 2, "Отрезок")
            a, b = self.interval
            require(number(a) < number(b), "Порядок границ исключения")


@dataclass(frozen=True)
class Window:
    name: str
    before: Interval | None
    after: tuple[Interval, ...] | None
    status: str
    exclusions: tuple[tuple[str, Interval | None], ...]
    permission: str = "unknown"


def subtract(zone, before, cuts, insertion=None):
    """Отрезки хранят граничные координаты без утверждения допуска на самом крае."""
    exclusions = tuple((c.id, c.interval) for c in cuts if c.zone == zone)
    if insertion is not None:
        exclusions = (("insertion", insertion),) + exclusions
    if before is None:
        return Window(zone, None, None, "unknown", exclusions)
    remaining = [before] if before[0] < before[1] else []
    uncertain = False
    for _, span in exclusions:
        if span is None:
            uncertain = True
            continue
        a, b = span
        new = []
        for lo, hi in remaining:
            if lo < min(a, hi):
                new.append((lo, min(a, hi)))
            if max(b, lo) < hi:
                new.append((max(b, lo), hi))
        remaining = new
    if uncertain and remaining:
        return Window(zone, before, None, "unknown", exclusions)
    return Window(zone, before, tuple(remaining),
                  "preliminary" if remaining else "absent", exclusions)


def tube_windows(h1, h2, length, d, cuts=(), *, synthetic=False):
    """d — занятая длина вдоль трубки в данном сценарии."""
    require(0 < number(h1) <= number(h2), "Порядок уступов")
    require(type(cuts) is tuple and all(type(c) is Cut for c in cuts)
            and len({c.id for c in cuts}) == len(cuts), "Повтор или тип исключения")
    require(length is None or number(length) >= 0, "Отрицательная длина")
    require(d is None or number(d) > 0 or (d == 0 and synthetic is True), "Недопустимое d")
    require(d is None or length is None or d <= length, "Вложение больше трубки")
    total = None if length is None else number(h2+length)
    a = subtract("A", (h1, h2), cuts)
    before = None if total is None else (h2, total)
    if d is None or total is None:
        b = subtract("B", before, cuts)
        if b.status != "absent":
            b = Window("B", before, None, "unknown", (("insertion", None),)+b.exclusions)
    else:
        end = h2 if d == length else total-d
        b = subtract("B", before, cuts, (end, total))
    return total, a, b
