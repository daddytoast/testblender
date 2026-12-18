"""Входной барьер B.4. Проверяется до импорта статической геометрии."""
from dataclasses import replace
from math import cos, radians
import json

from scripts.v2_09_b.snapshot import (VERSION, ENGINE, start, edit, loads, dumps,
                                     import_v2_inputs)
from .fixtures import B
from .test_gate import Log
from .test_fix import inclined, reverse, solve, chain, resize, update_edge, manual


def full(beta, residue=0):
    h = (100-residue)*cos(radians(beta))
    return inclined(beta,h,h)


def h01():
    log = Log()
    case = lambda title,x,expected,fn,tol=None: log.case("H01",title,x,expected,fn,tol)
    for beta in (0,30,42,60,80):
        a = full(beta)
        s = solve(a).chosen
        d = s.connections[-1].depth
        case("Аналитическое полное вложение",beta,(100,(),"absent",True),
             lambda:(d.d_tube,s.windows[0][3].after,s.windows[0][3].status,
                     d.boundary_basis is not None))
        case("Сохранён сырой остаток",beta,True,lambda:
             abs(d.remainder)<=d.roundoff_mm and d.raw_tube==d.d_geo/d.cosine and
             d.remainder==100-d.raw_tube)
        case("Обратный обход",beta,(),lambda:solve(reverse(a)).chosen.windows[0][3].after)
    for delta,status,win in ((1e-6,"unique","preliminary"),(-1e-6,"conflict",None),
                             (1e-12,"unique","unknown"),(-1e-12,"unique","unknown")):
        r = solve(full(42,delta))
        case("Граница без равенства",delta,(status,win),
             lambda:(r.status,r.chosen.windows[0][3].status if r.chosen else None))
        axial = solve(chain(d=100-delta))
        case("Соосный остаток",delta,(status,win),
             lambda:(axial.status,axial.chosen.windows[0][3].status if axial.chosen else None))
    case("Малый положительный отрезок",1e-6,45.000001,
         lambda:solve(full(42,1e-6)).chosen.windows[0][3].after[0][1],1e-10)
    for length,depth,expected in ((0,0,"absent"),(33,33,"absent"),(100,0,"preliminary"),
                                   (100,33,"preliminary")):
        case("Соосный стенд",(length,depth),expected,
             lambda:solve(resize(chain(d=depth),length)).chosen.windows[0][3].status)
    case("Отрицательная проекция",-1,"conflict",lambda:solve(inclined(0,-1,1)).status)
    case("Почти параллельно",89.999999999,"unknown",
         lambda:solve(full(89.999999999)).chosen.connections[-1].depth.status)
    a = manual()
    q = edit(start(a),resize(a,120))
    case("Замки и две ревизии","manual L120",(1,2,("pins","phi_deg"),True),lambda:
         (q.previous.ref[1],q.current.ref[1],q.current.inputs.links[-1].locks,loads(dumps(q))==q))
    b = chain(fixed=True)
    p = edit(start(b),resize(b,120))
    case("Откат при двух фиксаторах","112",("stale",1,True),lambda:
         (p.rejected[0].validity,p.current.ref[1],loads(dumps(p))==p))
    for beta in (42,80):
        p = start(full(beta))
        q = edit(p,replace(p.current.inputs,order=p.current.inputs.order[::-1]))
        case("Сохранение H01",beta,True,lambda:loads(dumps(q))==q and q.previous==p.current)
    folder = B/"implementation_v2_09_b3_fix"
    old = (folder/"minimal.json").read_text()
    log.bad("H01","Старый результат не current","graph/2",lambda:loads(old))
    for field in ("digest","ref"):
        broken = json.loads(old)
        broken["history"][-1][field] = "0"*64 if field=="digest" else ["asm:other",42]
        log.bad("H01","Проверка исторического входа",field,
                lambda:import_v2_inputs(json.dumps(broken)))
    def migration():
        docs = json.loads((folder/"04_results.json").read_text())
        docs["minimal"] = json.loads(old)
        count = 0
        for doc in docs.values():
            text = json.dumps(doc)
            new = start(import_v2_inputs(text))
            if (new.current.digest!=doc["history"][-1]["digest"] and
                loads(dumps(new))==start(import_v2_inputs(text))):
                count += 1
        return count
    case("Двойной импорт входов","graph/2",68,migration)
    for row in log.rows:
        row.update(schema=VERSION,algorithm=ENGINE)
    if any(r["status"]!="PASS" for r in log.rows):
        log.finish()
    print(VERSION,ENGINE,"H01 PASS",len(log.rows),"FAIL 0 SKIP 0")
    return log.rows


if __name__=="__main__":
    h01()
