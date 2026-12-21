"""Immutable pilot. Integrity is checked once at registration."""
import hashlib
import json
import re
from pathlib import Path
from . import library

PATH = Path(__file__).with_name("catalog.json")
DIGEST = "5bfa707a68a9b69e566909e7019abd608c2e5352384d01427b392120c52fc2d1"


def load(path=PATH):
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != DIGEST:
        raise ValueError("Каталог повреждён или изменён")
    data = json.loads(raw.decode("utf8"), object_pairs_hook=library.unique)
    return {c["id"]: dict(c, document=data["sources"][c["source"]]) for c in data["cards"]}


def search(cards, query, family):
    return [c for c in cards.values() if family in ("ALL", c["family"]) and
            query.strip().casefold() in " ".join(c[k] for k in ("article","brand","name")).casefold()]


def proposed(card):
    field = card["fields"]["outer"]
    if card["status"] == "manual" and field["status"] == "verified" and not field["conflict"]:
        return str(field["value"])
    return ""


def mm(text):
    text = text.strip().replace(",", ".")
    if not re.fullmatch(r"(?:[0-9]+(?:[.][0-9]*)?|[.][0-9]+)", text) or not 0 < library.number(float(text)):
        raise ValueError("Введите положительные размеры в мм")
    return library.number(float(text))


def prepare(card, diameter, length, factor):
    if not card or card["status"] != "manual":
        raise ValueError("Вставка из карточки запрещена")
    d, h = mm(diameter), mm(length)
    kind = "tube" if card["family"] == "T01" else "adapter"
    part = library.snapshot(kind, False, [["CYL",h,d]], [])
    library.assembly([["test",kind,False,part["zones"]]], [], [], factor)
    return library.instantiate(part), json.dumps(dict(card=card, incomplete=True,
        measured=dict(outer=d,visible=h)),ensure_ascii=False,allow_nan=False)
