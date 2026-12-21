"""Portable ordered snapshots with local keys and immutable D.7.2 evidence."""
from copy import deepcopy
import hashlib
import json
from uuid import UUID, uuid4

from . import library as lib
from .geometry import assembly, check_pairs, ROLES, MODES
from .library import fields, require

BOOK = "nakladka.assemblies"
ONE = "nakladka.assembly"


def digest(card):
    return hashlib.sha256(json.dumps(card, sort_keys=True).encode()).hexdigest()


# Only the eight insertable revision-1 cards, independent of the installed catalog.
EVIDENCE = {
    "13d05f0d746e929a0a35aee16b77957be680745f2561e8b0474db4664a91b628",
    "8b94030e9d570f9dcac76e5efb75f38534a31744a6c7e1bad0dc38373082dc35",
    "0c36c064a385d5b10451f31b24ff5169717af1e68b9d96e820fba8e7f18dd706",
    "ee87669325b3425e14fa29c4de0a82972d6e46734706eb7da28e53976afe61c1",
    "b5a04c6b0d8618b65a0191ec3680b86b6230f7429b5bda4795f5b21a3d0d680e",
    "4815e1dbdb0b7e9d9115a570e70e21c16337b7b93cf9a3334c8be208295375434",
    "cb9aaab756199a859c91f1f21c61521ad279ee661f7bc4399199b046975195bc",
    "1831b89c69705a91d1a3b2c833ddcce3c7a8be845be9d7552c006161267d3341",
}


def document(items, kind=BOOK):
    return dict(type=kind, version=3, length="mm", angle="deg", items=items)


def origin(info):
    if info is None:
        return ""
    fields(info, "card", "incomplete", "measured")
    require(info["incomplete"] is True and digest(info["card"]) in EVIDENCE,
            "Неподтверждённое происхождение детали")
    m = info["measured"]
    fields(m, "outer", "visible")
    lib.snapshot("adapter", False, [["CYL", m["visible"], m["outer"]]], [])
    return json.dumps(info, ensure_ascii=False)


def prepare(item, factor=1):
    fields(item, "id", "name", "positions", "joints")
    uid, name = item["id"], item["name"]
    require(type(uid) is str and UUID(uid).hex == uid)
    require(type(name) is str and name.strip() and name == name.strip() and name.isprintable(),
            "Укажите название сборки")
    positions, pairs = item["positions"], item["joints"]
    require(type(positions) is list and positions and type(pairs) is list and len(pairs)==len(positions)-1,
            "Проверьте детали и число стыков")
    rows, sides, origins, keys, joints = [], [], {}, [], []
    roles = {}
    for i, pos in enumerate(positions):
        fields(pos, "key", "part", "origin","role")
        require(pos["role"] in tuple(ROLES))
        require(pos["key"] == f"p{i}", "Неверный ключ позиции")
        part = lib.instantiate(pos["part"])
        key = part["uid"]
        keys.append(key)
        roles[key]=pos["role"]
        zones = [[z[0], *map(lib.number,z[1:])] for z in part["zones"]]
        rows.append([key, part["kind"], part["profiled"], zones])
        for side in part["sides"]:
            for k in ("angle","center","reach","height","width","diameter"):
                if k in side:
                    side[k] = lib.number(side[k])
            sides.append(side)
        origins[key] = origin(pos["origin"])
    for i, pair in enumerate(pairs):
        require(type(pair) is list and len(pair)==10 and pair[2] in tuple(MODES) and pair[:2]==[f"p{i+1}",f"p{i}"],
                "Неверная пара стыка")
        if pair[2] in ("auto","pyramid"):
            require(pair[5] in (0,90,180,270), "Проверьте поворот замка")
        require(all(lib.number(v)!=0 or v==0 for v in pair[3:]))
        joints.append([keys[i+1],keys[i],pair[2],*map(lib.number,pair[3:]),roles[keys[i+1]],roles[keys[i]]])
    check_pairs(rows,joints,legacy=True)
    if not any(j[2]=="legacy" for j in joints):
        assembly(rows,joints,sides,factor)
    return dict(rows=rows,roles=roles,sides=sides,origins=origins,joints=joints)


def validate(data, kind=BOOK):
    fields(data,"type","version","length","angle","items")
    require(type(data["version"]) is int and data == document(data["items"],kind),
            "Неверная версия, тип или единицы сборки")
    items = data["items"]
    require(type(items) is list and (kind==BOOK or len(items)==1))
    ids, names = set(), set()
    for item in items:
        prepare(item)
        require(item["id"] not in ids, "Повтор ID сборки")
        require(item["name"].casefold() not in names, "Введите другое название сборки")
        ids.add(item["id"])
        names.add(item["name"].casefold())
    return data


def decode(raw, kind=BOOK):
    data=json.loads(raw.decode("utf8"),object_pairs_hook=lib.unique)
    if isinstance(data,dict) and type(data.get("version")) is int and data["version"]==1:
        require(type(data.get("items")) is list)
        for item in data["items"]:
            fields(item,"id","name","positions","joints")
            require(type(item["positions"]) is list and type(item["joints"]) is list)
            for pos in item["positions"]:
                fields(pos,"key","part","origin")
                pos["role"]="plain"
            for j in item["joints"]:
                require(type(j) is list and len(j)==6)
                j[2:]=["legacy",*j[4:],0,0,0,*j[2:4]]
        data["version"]=2
    if isinstance(data,dict) and type(data.get("version")) is int and data["version"]==2:
        require(type(data.get("items")) is list)
        for item in data["items"]:
            require(type(item) is dict and type(item.get("joints")) is list)
            for pair in item["joints"]:
                require(type(pair) is list and len(pair)==10 and (pair[2]=="seat" or pair[5]==0))
        data["version"]=3
    return validate(data,kind)


def encode(data, kind=BOOK):
    return json.dumps(validate(data,kind),ensure_ascii=False,allow_nan=False,indent=2).encode()


def find(book, uid):
    for item in book["items"]:
        if item["id"] == uid:
            return item
    raise ValueError("Сборка не найдена")


def edit(book, action, uid="", name="", snapshot=None):
    data = deepcopy(book)
    if action in ("SAVE","IMPORT"):
        new = deepcopy(snapshot)
        new.update(id=uuid4().hex,name=(name.strip() or new.get("name","")))
        data["items"].append(new)
    else:
        item = find(data,uid)
        if action=="UPDATE":
            item.update(positions=snapshot["positions"],joints=snapshot["joints"])
        elif action=="RENAME":
            item["name"]=name.strip()
        elif action=="DELETE":
            data["items"].remove(item)
        else:
            raise ValueError("Неизвестная операция")
    return validate(data)


def write(path, previous, data, kind=BOOK):
    return lib.write(path,previous,data,lambda d:encode(d,kind),lambda raw:decode(raw,kind),kind==ONE)
