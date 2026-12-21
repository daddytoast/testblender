"""Portable part snapshots. No Blender objects or persistent scene identifiers."""
from copy import deepcopy
import json
import os
from pathlib import Path
from struct import pack, unpack
from tempfile import NamedTemporaryFile
from uuid import UUID, uuid4

from .geometry import DEFAULTS, PURPOSES, ROUND, assembly, finite


def require(condition, message="Неверный формат шаблона"):
    if not condition:
        raise ValueError(message)


def fields(obj, *keys):
    require(type(obj) is dict and set(obj) == set(keys))


def number(value):
    require(finite(value), "Проверьте числовые поля детали")
    return unpack("f", pack("f", value))[0]


def validate_part(part):
    fields(part, "kind", "profiled", "zones", "sides")
    require(part["kind"] in tuple(DEFAULTS) and type(part["profiled"]) is bool)
    require(type(part["zones"]) is list and type(part["sides"]) is list)
    zones = []
    for z in part["zones"]:
        require(type(z) is list and z and z[0] in ("CYL", "TAPER"))
        zones.append([z[0], *map(number, z[1:])])
    rows = [["part", part["kind"], part["profiled"], zones]]
    sides = []
    for index, side in enumerate(part["sides"]):
        require(type(side) is dict and side.get("kind") in tuple(PURPOSES))
        sizes = ("diameter",) if side["kind"] in ROUND else ("width", "height")
        numeric = ("center", "reach", "angle", *sizes)
        fields(side, "kind", "support", *numeric)
        require(side["support"] in ("AUTO", "ABOVE", "BELOW"), "Неверная опора")
        values = {k: number(side[k]) for k in numeric}
        require(0 <= values["angle"] < 360, "Угол вне диапазона")
        sides.append(dict(values, uid=str(index), owner="part", kind=side["kind"], support=side["support"]))
    # Use the same float32 measurements and geometry rules as the manual editor.
    assembly(rows, [], sides, 1)


def snapshot(kind, profiled, zones, sides):
    clean = []
    for side in sides:
        sizes = ("diameter",) if side["kind"] in ROUND else ("width", "height")
        clean.append({k: side[k] for k in ("kind", "center", "reach", "angle", "support", *sizes)})
    part = dict(kind=kind, profiled=profiled, zones=deepcopy(zones), sides=clean)
    validate_part(part)
    return part


def instantiate(part):
    validate_part(part)
    row = deepcopy(part)
    row["uid"] = uuid4().hex
    for side in row["sides"]:
        side.update(uid=uuid4().hex, owner=row["uid"])
    return row


def validate(data):
    fields(data, "version", "templates")
    require(type(data["version"]) is int and data["version"] == 1, "Неизвестная версия библиотеки")
    require(type(data["templates"]) is list)
    ids, names = set(), set()
    for entry in data["templates"]:
        fields(entry, "id", "name", "part")
        uid, name = entry["id"], entry["name"]
        require(type(uid) is str and UUID(uid).hex == uid and uid not in ids, "Неверный или повторный ID")
        ids.add(uid)
        require(type(name) is str and name.strip() and name.strip() == name and name.isprintable(),
                "Введите название шаблона без управляющих символов")
        require(name.casefold() not in names, "Такое название уже есть. Выберите другое")
        names.add(name.casefold())
        validate_part(entry["part"])
    return data


def unique(pairs):
    require(len(pairs) == len(dict(pairs)), "Повтор ключа JSON")
    return dict(pairs)


def decode(raw):
    try:
        return validate(json.loads(raw.decode("utf-8"), object_pairs_hook=unique))
    except RecursionError as exc:
        raise ValueError("Слишком глубокий JSON") from exc


def encode(data):
    return json.dumps(validate(data), ensure_ascii=False, indent=2, allow_nan=False).encode("utf-8")


def find(data, uid):
    for entry in data["templates"]:
        if entry["id"] == uid:
            return entry
    raise ValueError("Шаблон не найден. Обновите список")


def edited(data, action, uid="", name="", part=None):
    result = deepcopy(data)
    if action == "SAVE":
        result["templates"].append(dict(id=uuid4().hex, name=name.strip(), part=deepcopy(part)))
    elif action == "RENAME":
        find(result, uid)["name"] = name.strip()
    elif action == "DELETE":
        result["templates"].remove(find(result, uid))
    else:
        raise ValueError("Неизвестная операция")
    return validate(result)


def read_bytes(path):
    try:
        return path.read_bytes()
    except FileNotFoundError:
        return None


def load(path):
    raw = read_bytes(path)
    return (decode(raw) if raw is not None else dict(version=1, templates=[])), raw


def write(path, previous, data, encode=encode, decode=decode, exchange=False):
    raw = encode(data)
    if previous is not None and not exchange:
        decode(previous)
    path.parent.mkdir(parents=True, exist_ok=True)
    lock = path.with_suffix(".lock")
    try:
        token = lock.open("xb")
    except FileExistsError as exc:
        raise ValueError("Библиотека занята. Проверьте файл parts.lock") from exc
    temp = None
    try:
        token.close()
        with NamedTemporaryFile(dir=path.parent, delete=False) as stream:
            temp = Path(stream.name)
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        require(decode(temp.read_bytes()) == data, "Ошибка проверки записи")
        require(read_bytes(path) == previous, "Файл изменён извне. Обновите список")
        os.replace(temp, path)
        return raw
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)
        lock.unlink(missing_ok=True)
