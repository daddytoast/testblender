"""Local cylindrical spans in mm, before checking neighbouring parts."""
from .geometry import chain, side_plan

def local_bands(rows, joints, sides):
    _, _, spans = chain(rows, joints)
    plan, _ = side_plan(rows, spans, sides)
    cuts = {uid: [] for uid in spans}
    for side in sides:
        spec = plan[side["uid"]]
        h, r = spec["center"], spec["height"]/2
        if not h-r < h+r:
            raise ValueError("Недостаточная точность границ")
        cuts[side["owner"]].append((h-r, h+r))
    result = {}
    for uid, kind, _, zones in rows:
        runs = []
        z = 0.0
        for zone in reversed(zones):
            end = z + zone[1]
            if zone[0] == "CYL":
                d = zone[2]
                if runs and runs[-1][1:] == (z, d):
                    runs[-1] = (runs[-1][0], end, d)
                else:
                    runs.append((z, end, d))
            z = end
        parts = []
        obstacles = sorted(cuts[uid])
        for lo, hi, diameter in runs:
            for a, b in obstacles:
                if a >= hi or lo >= hi:
                    break
                if b <= lo:
                    continue
                if a > lo:
                    parts.append((lo, a, diameter))
                lo = max(lo, b)
            if lo < hi:
                parts.append((lo, hi, diameter))
        result[uid] = parts
    return result


def classify(info):
    """Only explicit structured evidence can exclude a whole moving region."""
    card = info.get("card", {})
    for record in (info, card):
        if record.get("family") == "R01":
            return "R01"
        for field in ("function", "motion"):
            value = record.get(field)
            if value in ("moving", "mobile", "torsion", "torsional", "shock_absorbing",
                         "shock", "damper", "amortizing") or value is True:
                return "Подвижная, торсионная или амортизирующая область"
    return ""


def describe(rows, joints, sides, origins):
    spans = local_bands(rows, joints, sides)
    result = {}
    for uid, _, _, zones in rows:
        exclusion = classify(origins.get(uid, {}))
        own = [s for s in sides if s["owner"] == uid]
        notes = []
        if exclusion:
            notes.append("Исключено · " + exclusion)
        else:
            notes.append("Функция требует уточнения")
            notes.append("Границы по торцам и смене профиля")
            if any(z[0] == "TAPER" for z in zones):
                notes.append("Переходы исключены")
            if own:
                notes.append("Вычтены проекции выступов на ось")
            if not spans[uid]:
                notes.append("Цилиндры полностью перекрыты" if any(z[0]=="CYL" for z in zones)
                             else "Нет цилиндрических зон")
        if any(s["kind"]=="BUTTON" for s in own):
            notes.append("Кнопка: ход и доступ пальца неизвестны")
        result[uid] = dict(intervals=[] if exclusion else spans[uid], notes=notes,
                           status="excluded" if exclusion else "requires_clarification")
    return result
