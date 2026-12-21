"""Inspection only. All distances in local millimetres."""
import math


def options(state):
    for uid, kind, _, _ in state["rows"]:
        item = state["bands"][uid]
        if item["status"] == "excluded" or item["segments"] is None:
            continue
        for (_, _, diameter), segment in reversed(list(zip(item["intervals"], item["segments"], strict=True))):
            for a,b in reversed(segment["outside"]):
                if a < b:
                    yield (uid,a,b,diameter,state["algorithm"],state["bandStamp"])


def centers(a,b,width):
    if any(type(x) not in (int,float) or not math.isfinite(x) for x in (a,b,width)) or width<=0 or b<=a:
        raise ValueError("Введите конечную ширину больше нуля")
    lo,hi=a+width/2,b-width/2
    if b-a<=width or hi-lo<=64*math.ulp(max(abs(a),abs(b),width)):
        return None
    if lo==a or hi==b:
        raise ValueError("Недостаточная точность ширины")
    return lo,hi


def limits(a,b):
    for digits in (6,9,12,17):
        left,right=format(a,f".{digits}g"),format(b,f".{digits}g")
        if left!=right:
            return f"({left} … {right})"
    raise ValueError("Неразличимые границы")
