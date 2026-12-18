"""Канонический JSON. Производные результаты всегда сверяются пересчётом."""
from dataclasses import asdict, fields, is_dataclass
import json
from types import UnionType
from typing import get_args, get_origin, get_type_hints

from .frames import number, require
from .records import Snapshot
from .templates import build


def _unique(pairs):
    result = dict(pairs)
    require(len(result) == len(pairs), "Повтор ключа JSON")
    return result


def _reject(token):
    raise ValueError(f"Недопустимая константа {token}")


def parse(text):
    return json.loads(text, object_pairs_hook=_unique, parse_constant=_reject,
                      parse_float=lambda x: number(float(x)))


def _decode(cls, value):
    origin, args = get_origin(cls), get_args(cls)
    if origin is UnionType:
        for alt in args:
            try:
                return _decode(alt, value)
            except ValueError:
                continue
        raise ValueError("Недопустимый вариант поля")
    if origin is tuple:
        require(type(value) is list, "Ожидался JSON-массив")
        if args[-1] is Ellipsis:
            return tuple(_decode(args[0], x) for x in value)
        require(len(args) == len(value), "Неверная длина массива")
        return tuple(_decode(t, x) for t, x in zip(args, value))
    if is_dataclass(cls):
        hints = get_type_hints(cls)
        require(type(value) is dict and set(value) == {f.name for f in fields(cls)},
                f"Неверные поля {cls.__name__}")
        return cls(**{k: _decode(hints[k], v) for k, v in value.items()})
    if cls is float:
        return number(value)
    require(type(value) is cls, "Тип значения")
    return value


def document(snapshot):
    require(type(snapshot) is Snapshot, "Нужен снимок")
    models = []
    for item in snapshot.instances:
        model = build(snapshot, item)
        data = asdict(model)
        data["calculation"] = {"revision": snapshot.version, "method": model.recipe,
                               "inputs": model.evidence, "scenario": item.ref,
                               "template": item.template}
        data["metrics"] = dict(model.metrics)
        data["inventory"] = dict(model.inventory)
        for record, region in zip(data["regions"] or (), model.regions or ()):
            if region.shape is not None:
                record["shape"]["kind"] = type(region.shape).__name__
            record["bounds_mm"] = region.extent()
        models.append(data)
    return {"snapshot": asdict(snapshot), "derived": models}


def _encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False, indent=2)+"\n"


def dumps(snapshot):
    return _encode(document(snapshot))


def loads(text):
    root = parse(text)
    require(type(root) is dict and set(root) == {"snapshot", "derived"}, "Корень документа")
    snapshot = _decode(Snapshot, root["snapshot"])
    require(dumps(snapshot) == _encode(root), "Результат не соответствует входам")
    return snapshot
