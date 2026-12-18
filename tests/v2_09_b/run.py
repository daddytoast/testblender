"""Воспроизводимая приёмка B.2. Запуск из корня проекта через python3 -B -m."""
import argparse
import csv
from dataclasses import FrozenInstanceError, replace
from hashlib import sha256
import json
from math import acos, degrees, pi
from pathlib import Path
import platform

from scripts.v2_09_b import codec
from scripts.v2_09_b.frames import Pose, anatomical, I
from scripts.v2_09_b.records import VERSION, Snapshot
from scripts.v2_09_b.shapes import Box, Cylinder, Frustum, Profile, Tube, Part, bounds
from scripts.v2_09_b.templates import build, Attachment, Region
from scripts.v2_09_b.zones import Cut, tube_windows
from .fixtures import fixture, file_hash, ref, A, B0, ROOT


def flat(value):
    if isinstance(value, (tuple, list)):
        return [x for part in value for x in flat(part)]
    return [value]


class Results:
    def __init__(self):
        self.rows = []

    def case(self, group, title, inputs, expected, evaluate, tolerance=None, reject=None):
        row = dict(id=f"{group}.{1+sum(x['group']==group for x in self.rows):02}",
                   group=group, title=title, inputs=inputs, expected=expected,
                   actual=None, tolerance=tolerance, error=None, status="FAIL", reason="",
                   schema=VERSION, python=platform.python_version())
        try:
            actual = evaluate()
            if reject:
                row.update(actual="принято", reason="Ожидался отказ")
            elif tolerance is None:
                row["actual"] = actual
                if json.dumps(actual, sort_keys=True) == json.dumps(expected, sort_keys=True):
                    row.update(status="PASS", reason="Точное совпадение")
                else:
                    row["reason"] = "Расхождение данных"
            else:
                error = max(abs(a-b) for a,b in zip(flat(actual), flat(expected), strict=True))
                row.update(actual=actual, error=error, reason="Максимальная абсолютная ошибка")
                if error <= tolerance:
                    row["status"] = "PASS"
        except Exception as exc:
            row.update(actual=type(exc).__name__, reason=str(exc))
            if reject and isinstance(exc, reject):
                row["status"] = "PASS"
        self.rows.append(row)

    def bad(self, group, title, inputs, action, exc=ValueError):
        self.case(group, title, inputs, exc.__name__, action, reject=exc)


def verify_a():
    data = codec.parse((A/"data/components.json").read_text())
    manifest = codec.parse((A/"data/photo_manifest.json").read_text())["photos"]
    external = Path("/home/dev/nakladka-components/Nakladka_V2_09_A_handoff_v02")
    photos = {p["path"] for p in manifest}
    verified = sum(file_hash(external/p["path"]) == p["sha256"]
                   and (external/p["path"]).stat().st_size == p["bytes"] for p in manifest)
    knees = codec.parse((A/"data/knee_catalog.json").read_text())["entries"]
    for entry in data["components"]+knees:
        if not (A/entry["source"]).is_file() or not set(entry["photos"]) <= photos:
            raise ValueError("Разрыв ссылок карточки")
    with (A/"data/registry.csv").open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream, delimiter=";", strict=True))
    table = {(e["id"],k):p for e in data["components"] for k,p in e["fields"].items()}
    matching = sum(all(("" if p[key] is None else str(p[key])) == r[key]
                       for key in ("value","unit","status","source"))
                   for r in rows for p in [table[r["id"],r["parameter"]]])
    return len(photos), verified, len(table), matching, len(knees)


def search_rows():
    wanted = {"S12-P007-d39823c6b0", "S12-P007-72b5fbcf63"}
    with (B0/"03_components.csv").open(encoding="utf-8-sig") as stream:
        return sorted((r["артикул_группа"], r["статус"], r["данные_источника"])
                      for r in csv.DictReader(stream,delimiter=";") if r["id"] in wanted)


def test_data(s, out):
    case, bad = out.case, out.bad
    f = {p.ref:p for p in s.fields}
    def values(*names):
        return tuple(f[ref(name)].value for name in names)
    case("D01", "Фото, локаторы, реестр, колени", "A v02", (43,43,152,152,24), verify_a)
    case("D01", "Паспорта", "Все источники", True,
         lambda: all(file_hash(ROOT/x.path)==x.sha256 for x in s.sources))
    sample = s.templates[0]
    newer = replace(sample, ref=(sample.ref[0],2), locator="новая редакция E")
    two = replace(s, templates=s.templates+(newer,))
    case("D01", "Ссылка остаётся на первой версии", sample.ref, (sample.ref,sample.locator),
         lambda: (two.parameters(two.instances[0])[0].ref,two.parameters(two.instances[0])[0].locator))
    source = replace(s.sources[0], ref=("src:S01",1))
    shock = next(t for t in s.templates if t.recipe=="shock")
    case("D01", "Разделение имён", "S01", ("src:S01","family:S01"),
         lambda: (replace(s,sources=s.sources+(source,)).sources[-1].ref[0], shock.family))
    case("D02", "Высоты и ширина", "6A20=10", (25,43,56,85),
         lambda: values("catalog.system","catalog.mount","L01-001.H","L01-001.W_total"))
    case("D02", "Методы и точность", "6A20=10", [("K",None)]*2+[("M",None)]*2,
         lambda: [(f[ref(n)].grade,f[ref(n)].uncertainty) for n in
                  ("catalog.system","catalog.mount","L01-001.H","L01-001.W_total")])
    sample_f = f[ref("L01-001.H")]
    case("D03", "Пустая величина, ноль, сырая строка", "A", (None,0,"33/500"),
         lambda: values("T01-002.L_insert","V01-001.e","T01-002.H_raw"))
    for v in ("NaN","Infinity","-Infinity","1e999"):
        bad("D03","Неконечное число",v,lambda:codec.parse(v))
    bad("D03","Повтор ключа", "x", lambda:codec.parse('{"x":1,"x":2}'))
    bad("D03","Повтор ID",sample_f.ref,lambda:replace(s,fields=s.fields+(sample_f,)))
    bad("D03","Чужая единица","cm",lambda:replace(sample_f,unit="cm"))
    case("D04","Два контекста","7H13CE",(36,38.2),lambda:values("catalog.eu","catalog.ru"))
    case("D04","Спорный диаметр","2R57/58",(30,34,None),
         lambda:values("catalog.title","catalog.table","catalog.unresolved"))
    case("D04","Пустые строки не дают размер","S12 лист 7",
         [("2516В","K","null"),("2616","K","null")],search_rows)
    case("D04","Исключение пустых строк из набора","S12 лист 7",False,
         lambda:any("S12-P007" in p.locator for p in s.fields))

    x = replace(sample_f, ref=ref("other"), raw="56,0", bases=("A","B"))
    y = replace(x,ref=ref("alternative"),raw="57",value=57,conflicts=(x.ref,))
    x = replace(x,conflicts=(y.ref,))
    conflict = replace(s,fields=s.fields+(x,y))
    case("Q01","Два конфликтующих обмера", "M", [(56,"56,0"),(57,"57")],
         lambda:[(p.value,p.raw) for p in codec.loads(codec.dumps(conflict)).fields[-2:]])
    case("Q01","То же число, разные базы",56,True,
         lambda: x.value==sample_f.value and x.bases != sample_f.bases)
    experiment = replace(x,grade="E",conflicts=())
    a = s.instances[0]
    bad("Q01","Запрет подмены M на E",a.ref,lambda:replace(s,fields=s.fields+(experiment,),
        instances=(replace(a,fields=tuple(r for r in a.fields if f[r].quantity!="H")+(x.ref,)),)))
    bad("Q01","Неразрешимый источник","src:ghost",
        lambda:replace(s,fields=(replace(sample_f,source=("src:ghost",1)),)))
    bad("Q01","Тип ссылки","источник вместо поля",lambda:replace(a,fields=(sample_f.source,)))
    bad("Q01","Нет версии шаблона","99",lambda:replace(s,instances=(replace(a,template=(a.template[0],99)),)))
    cycle = (replace(x,grade="R",inputs=(y.ref,)),replace(y,grade="R",inputs=(x.ref,)))
    def substituted():
        t = replace(sample,defaults=(x.ref,))
        return replace(conflict,templates=(t,),instances=(a,))
    bad("Q01","Два измерения H на разных базах","неоднозначный выбор",substituted)
    bad("Q01","Цикл расчётов","x→y→x",lambda:replace(s,fields=s.fields+cycle))
    for value in (True,"33/500",0,-1,None):
        bad("Q01","Неверный тип, знак или null для H",value,lambda:replace(sample_f,value=value))
    bad("Q01","Неизвестная величина","foo",lambda:replace(x,quantity="foo"))
    bad("Q01","Размерность","deg",lambda:replace(x,unit="deg"))
    bad("Q01","Подмена типа ревизии","true",lambda:replace(x,ref=("field:x",True)))
    bad("Q01","Отрицательная погрешность",-1,lambda:replace(x,uncertainty=-1))

    other = replace(a,ref=("inst:second",1),unknowns=())
    duplicate = replace(s,instances=(a,other))
    for kind in ("port","region"):
        def qualified():
            loaded = codec.loads(codec.dumps(duplicate))
            def keys(ss):
                return [i.key(kind,getattr(build(ss,i),kind+"s")[0].id) for i in ss.instances]
            l, r = keys(loaded)
            return l[2]==r[2],l!=r,keys(loaded)==keys(duplicate)
        case("Q02","Квалифицированное имя",kind,(True,True,True),qualified)
    bad("Q02","Группа вне шаблона","local:x",
        lambda:replace(s,instances=(replace(a,group_map=(("local:x",None),)),)))
    bad("Q02","Необъявленная внешняя группа","group:x",
        lambda:replace(s,instances=(replace(a,group_map=(("local:body","group:x"),)),)))
    case("Q02","Пустой список и неизвестность","unknowns",(None,()),
         lambda:tuple(i.unknowns for i in codec.loads(codec.dumps(replace(duplicate,
             instances=(replace(a,unknowns=None),other)))).instances))
    case("Q02","Положительная привязка групп","local:body → group:host",True,
         lambda: codec.loads(codec.dumps(replace(s,groups=("group:host",),
             instances=(replace(a,group_map=(("local:body","group:host"),)),)))).groups==("group:host",))
    def independent_instance():
        mini = minimal(s)
        it = mini.instances[0]
        t = replace(mini.templates[0], defaults=it.fields)
        size = replace(mini.fields[1],ref=("field:alternate_length",1),value=90,raw="90")
        first = replace(it, fields=())
        second = replace(it,ref=("inst:alternate",1),fields=(size.ref,))
        snap = replace(mini,templates=(t,),instances=(first,second),fields=mini.fields+(size,))
        return [build(snap, i).region("tube").shape.length for i in snap.instances]
    case("Q06","Два экземпляра с общим шаблоном","80 и локальная поправка 90",[80,90],
         independent_instance)
    first = codec.dumps(s)
    digest = lambda txt:sha256(txt.encode()).hexdigest()
    case("Q06","Два независимых построения","fixture",digest(first),lambda:digest(codec.dumps(fixture())))
    case("Q06","Сохранение и чтение","UTF-8",True,lambda:codec.loads(first)==s)
    bad("Q06","Неизменяемость шаблона",sample.ref,lambda:setattr(sample,"locator","x"),FrozenInstanceError)
    bad("Q06","Неизменяемость поля",x.ref,lambda:setattr(x,"value",55),FrozenInstanceError)
    bad("Q06","Неизвестная версия","future",lambda:codec.loads(first.replace(VERSION,"future")))
    altered = codec.parse(first)
    altered["derived"][0]["metrics"]["ear_edge_if_centered"] = 999
    bad("Q06","Устаревший результат","изменена граница уха",lambda:codec.loads(json.dumps(altered)))
    case("Q06","Минимальный снимок","один экземпляр",True,lambda:codec.loads(codec.dumps(minimal(s)))==minimal(s))


def minimal(s):
    i = next(i for i in s.instances if i.state=="plain")
    t, args = s.parameters(i)
    sources = tuple(p for p in s.sources if p.ref == t.source)
    return Snapshot(sources,tuple(args.values()),(t,),(i,),())



def test_math(out):
    case, bad = out.case, out.bad
    c = Cylinder(10,80)
    for name,obj,expected in (
        ("Цилиндр",c,8000*pi),("Канал",Tube(10,80,6,"synthetic"),5120*pi),
        ("Бокс",Box((2,3,4)),24),("Конус",Frustum(3,0,6),18*pi),
        ("Усечённый конус",Frustum(2,4,3),28*pi),
        ("Профиль",Profile(((0,2),(3,4),(5,4))),60*pi)):
        case("D05",name+" объём",repr(obj),expected,obj.volume,1e-8)
    for p,expected in (((10,0,0),True),((0,0,80),True),((0,0,81),False),((10.1,0,1),False)):
        case("D05","Конечный цилиндр",p,expected,lambda:c.contains(p))
    for obj,expected in ((c,((-10,10),(-10,10),(0,80))),
                         (Box((2,4,6)),((-1,1),(-2,2),(-3,3))),
                         (Frustum(3,2,5),((-3,3),(-3,3),(0,5))),
                         (Profile(((-1,2),(2,5),(3,1))),((-5,5),(-5,5),(-1,3)))):
        case("D05","Экстремумы",repr(obj),expected,lambda:bounds((Part(obj),)),1e-8)
    parts = (Part(c,Pose.rotation((0,1,0),90)),Part(Box((4,4,4)),Pose(t=(-5,0,0))))
    case("D05","Композиция",repr(parts),((-7,80),(-10,10),(-10,10)),lambda:bounds(parts),1e-8)
    for name,action in (("r<0",lambda:Cylinder(-1,2)),("L=0",lambda:Cylinder(1,0)),
                        ("повтор z",lambda:Profile(((2,1),(2,3)))),
                        ("отрицательный радиус",lambda:Profile(((1,-2),(3,2)))),
                        ("нулевые радиусы",lambda:Frustum(0,0,1)),
                        ("неизвестная полость",lambda:Tube(10,80,5,"guess")),
                        ("нулевая ось",lambda:Pose.rotation((0,0,0),1))):
        bad("D05","Некорректный примитив или ось",name,action)

    # Независимый эталон из целочисленного кватерниона (w,x,y,z)=(1,2,3,4).
    mat = ((-20,4,22),(20,-10,20),(10,28,4))
    r = tuple(tuple(a/30 for a in row) for row in mat)
    p = Pose.rotation((2,3,4), degrees(2*acos(1/30**0.5)), (30,-60,90))
    case("Q04","Поворот", "q=(1,2,3,4)/√30",r,lambda:p.R,1e-10)
    case("Q04","Точка",(30,60,-30),(-4,-80,152),lambda:p.apply((30,60,-30)),1e-8)
    case("Q04","Обратный перенос",p.t,(30,-108,6),lambda:p.inverse().t,1e-8)
    case("Q04","Обратное вращение","Rᵀ",tuple(zip(*r)),lambda:p.inverse().R,1e-10)
    case("Q04","Ортогональность","Rᵀ R",I,lambda:p.inverse().compose(p).R,1e-10)
    case("Q04","Композиция переносов","T T⁻¹",(0,0,0),lambda:p.compose(p.inverse()).t,1e-8)
    def det():
        (a,b,c),(d,e,f),(g,h,i)=p.R
        return a*(e*i-f*h)-b*(d*i-f*g)+c*(d*h-e*g)
    case("Q04","Определитель","R",1,det,1e-10)
    for side,x in (("left",-15),("right",15)):
        case("Q04","Анатомический ввод",side,(x,-3,-40),lambda:anatomical(15,-3,40,side))
    for row in ((-1,0,0),(1,0.1,0),(True,0,0),(float("nan"),0,0)):
        bad("Q04","Первая строка R",repr(row),lambda:Pose((row,I[1],I[2])))
    bad("Q04","Неконечный перенос","inf",lambda:Pose(t=(float("inf"),1,0)))
    bad("Q04","Нулевая нормаль P01","0",lambda:Attachment(normal=(0,0,0)))


def test_zones(out):
    case,bad = out.case,out.bad
    for name,spans,a,b in (
        ("раздельные",(("B",60,65),("B",80,85)),((15,45),),((45,60),(65,80),(85,112))),
        ("перекрытие",(("B",60,80),("B",70,90)),((15,45),),((45,60),(90,112))),
        ("касание",(("B",112,120),),((15,45),),((45,112),)),
        ("всё",(("B",35,120),),((15,45),),()),
        ("неизвестно",(("B",None,None),),((15,45),),None),
        ("только A",(("A",20,25),),((15,20),(25,45)),((45,112),)),
        ("неизвестно A",(("A",None,None),),None,((45,112),)),
    ):
        cuts = tuple(Cut(label,zone,None if lo is None else (lo,hi))
                     for label,(zone,lo,hi) in zip(("tool","ear"),spans))
        def evaluate():
            _,first,last = tube_windows(15,45,100,33,cuts,synthetic=True)
            return first.after,last.after,sorted(k for w in (first,last) for k,_ in w.exclusions)
        case("Q05",name,spans,(a,b,sorted(["insertion"]+[c.id for c in cuts])),evaluate)
    def repeat():
        initial=tube_windows(15,45,100,33,cuts)
        return all(tube_windows(15,45,100,33,cuts)==initial for _ in range(100))
    case("Q05","Повторяемость","100 раз",True,repeat)
    case("Q05","Глубина неизвестна","Lt соседней втулки 33",None,
         lambda:tube_windows(15,45,100,None)[2].after)
    for length,d in ((100,101),(100,-1),(-1,0)):
        bad("D08","Конфликт длин",(length,d),lambda:tube_windows(15,45,length,d,synthetic=True))
    bad("D08","Нулевая глубина вне синтетики",0,lambda:tube_windows(15,45,100,0))
    bad("Q05","Повтор ID","tool",lambda:tube_windows(15,45,100,33,cuts+cuts))


def test_models(s,out):
    case, bad = out.case, out.bad
    m = {i.state:build(s,i) for i in s.instances}
    fields = {p.ref:p.value for p in s.fields}
    def metric(name,key):
        return dict(m[name].metrics)[key]
    def roles(name,role):
        return [r.id for r in m[name].regions if r.role==role]
    def ports(name):
        return [p.kind for p in m[name].ports]
    case("D06","Два свободных торца","plain",["tube","tube"],lambda:ports("plain"))
    case("D06","Встречные наружные нормали","plain",[-1,1],
         lambda:[p.face.R[2][2] for p in m["plain"].ports])
    case("D06","Короткая головка","h1=12 L40",(52,12,(),["receiver","tube"]),
         lambda:(metric("short","H_total"),metric("short","h2"),m["short"].windows[0].after,ports("short")))
    for name,total,b in (("open",145,((45,112),)),("full",78,()),("zero",145,((45,145),)),
                         ("unknown",145,None),("missing",None,None),("T01-002",None,None)):
        a0,b0=m[name].windows
        group="D07" if name in ("open","full") else "D08"
        case(group,"H_total и B",name,(total,b),lambda:(metric(name,"H_total"),b0.after))
        case(group,"Независимая A",name,(((15,45),),"preliminary","unknown"),
             lambda:(a0.after,a0.status,a0.permission))
    case("D08","A не зависит от B","сравнение L100 и L33",True,
         lambda:m["open"].windows[0]==m["full"].windows[0])
    case("D07","До и после","open",((45,145),67),
         lambda:(m["open"].windows[1].before, m["open"].windows[1].after[0][1]-45))
    case("D07","Нет нулевого тела","full",["A.1"],lambda:roles("full","candidate"))
    case("D09","Гипотеза длинной серии","H60 и H40",(20,0,[]),
         lambda:(metric("series60","hypothesis_length"),metric("limit","hypothesis_length"),
                 roles("limit","candidate")))
    case("D09","Короткий профиль","H35",(((15,33),(18,36),(20,33)),None,18),
         lambda:(metric("D01-002","samples"),m["D01-002"].region("middle").shape,
                 fields[ref("D01-002.z_min")]))
    case("D09","Независимые выступы на стенде E","2 ряда по 4 на Ø44, p8",
         ((22,30),(-3,3),(2,8)),lambda:m["series60"].region("screw.a.1").extent(),1e-8)
    case("D09","Второй ряд, противоположный азимут","синтетика",
         ((-30,-22),(-3,3),(52,58)),lambda:m["series60"].region("screw.b.3").extent(),1e-8)
    case("D09","Винты двух рядов, p отдельно","D01-001",(5,55,0,8),
         lambda:metric("D01-001","screw_rows"))
    case("D09","Прямизна не присвоена","D01-001","unknown",
         lambda:m["D01-001"].region("band").assertion)
    case("D09","Ряд A без каталожных 37 и 55","D01_family",[40,45,50,60,65,75,80,90],
         lambda:next(f["candidate_lengths_mm"] for f in codec.parse(
             (A/"data/families.json").read_text())["families"] if f["id"]=="D01"))
    case("D10","Ухо отдельно","W46 B23 He12 e0",((19,27),(-11.5,11.5),(0,12)),
         lambda:m["V01-001"].region("ear").extent(),1e-8)
    case("D10","Прорезь, остаток, вставление","V01-001",(7,1,None,[]),
         lambda:(metric("V01-001","overlap"),metric("V01-001","residual"),
                 metric("V01-001","actual_insertion"),roles("V01-001","candidate")))
    case("D10","Все четыре непроверенных винта","V01-001",[None]*4,
         lambda:[m["V01-001"].region(f"adjust.{k}").shape for k in range(1,5)])
    case("D11","Разные ответные части","G01",("pyramid","receiver"),
         lambda:(ports("G01-001")[-1],ports("G01-002")[-1]))
    case("D11","Невязки не исправлены","G01-001",(31,32,12,13,18,20),
         lambda:(metric("G01-001","chain"),fields[ref("G01-001.H")],metric("G01-001","residual"),
                 fields[ref("G01-001.Hp")],metric("G01-001","thread_body"),fields[ref("G01-001.Zp")]))
    case("D11","Базы независимых наблюдений","J и g",
         (("внешний торец резьбы 010","внешний торец резьбы 008"),("Dc 010","Dc 008")),
         lambda:tuple(next(p.bases for p in s.fields if p.ref==ref(k)) for k in ("pair.J","pair.g")))
    case("D11","Метки 0 и 38, g и сокращение габарита","пара G01",(38,5,17,17),
         lambda:(fields[ref("pair.J")]-0,fields[ref("pair.g")],fields[ref("pair.sum_H_minus_J")],
                 fields[ref("G01-001.H")]+fields[ref("G01-002.H")]-fields[ref("pair.J")]))
    case("D12","Независимость E и W","L01-001",(10,85,25,None),
         lambda:(metric("L01-001","unsigned_offset"),fields[ref("L01-001.W_total")],
                 metric("L01-001","button_axis_z"),metric("L01-001","offset_sign")))
    for q,projection in ((0,42),(5,37)):
        case("D12","От местной стенки",q,projection,
             lambda:dict(metric("L01-001","q_projection"))[q])
    case("D13","Клапан вне цепи и состояния диска","P01-001",(20,13,((0,0),(2,-2)),[],None),
         lambda:(fields[ref("P01-001.H")],fields[ref("P01-001.He")],metric("P01-001","q_displacement"),
                 ports("P01-001"),m["P01-001"].attachment.point))
    case("D13","Группы и пределы","R01-001",(113,5,None,None,["local:foot"]*2+["local:socket"]*5),
         lambda:(fields[ref("R01-001.H")],fields[ref("R01-001.neck_visible")],
                 metric("R01-001","stroke"),metric("R01-001","theta_limits"),
                 [r.group for r in m["R01-001"].regions if r.id.startswith("section.")]))
    for tag,z in (("minus",6),("plus",-6),("level",0)):
        for suffix,w in (("Known",3),("Unknown",None)):
            name=tag+suffix
            case("D14","Край, проекция, бортик и запрет",name,(z,(60,40),w,[],True),
                 lambda:(metric(name,"rim_z"),metric(name,"opening"),metric(name,"rim_width"),
                         roles(name,"candidate"),all(r.permission=="forbidden" and r.shape is None
                                                    for r in m[name].regions)))
    case("D15","Системная величина отдельно","S13 20",("system_height",-7),
         lambda:next((p.quantity,p.value) for p in s.fields if p.ref==ref("catalog.negative")))
    for name in ("knee","pump","shock","connector"):
        case("D15","Только данные",name,(None,None),lambda:(m[name].ports,m[name].regions))
    def partial():
        small = minimal(s)
        new = replace(small.fields[1],grade="?",raw=None,value=None)
        reduced = replace(small,fields=small.fields[:1]+(new,))
        model = build(reduced,reduced.instances[0])
        return model.region("tube").shape,model.ports[0].face.t,model.ports[1].face
    case("Q03","Неизвестная длина не заменена нулём","plain",(None,(0,0,0),None),partial)
    case("Q03","Независимость полноты части и списка","plain",("complete","partial"),
         lambda:(m["plain"].region("tube").coverage,dict(m["plain"].inventory)["envelope"]))
    case("Q03","Сырой габарит с неизвестным каналом","plain",("synthetic_exact","unknown","partial"),
         lambda:(m["plain"].region("tube").assertion,m["plain"].region("bore").assertion,
                 dict(m["plain"].inventory)["envelope"]))
    case("Q03","Сплошной габарит приёмника","V01",("approximation","unknown","unknown"),
         lambda:tuple(m["V01-001"].region(k).assertion for k in ("body","bore","adjust.1")))
    case("Q03","Условное ухо и неизвестный винт","V01",(27.0,None),
         lambda:(metric("V01-001","ear_edge_if_centered"),m["V01-001"].region("adjust.1").shape))
    case("Q03","Нет автоматического разрешения","все",True,
         lambda:all(r.permission in ("unknown","forbidden") for x in m.values() for r in x.regions or ()))
    for name in ("L01-001","P01-001"):
        case("Q03","Функции отдельно",name,(True,True,True),
             lambda:tuple(bool(roles(name,k)) for k in ("access","motion","forbidden")))
    bad("Q03","Физическая гарантия без протокола","outer_bound",lambda:Region(
        "fake","envelope","local:body",Cylinder(1,1),Pose(),"outer_bound","complete","unknown","E"))
    case("Q04","Эксцентрик, независимая вторая рамка","E01 +100",(23.917310096,0,139.026806874),
         lambda:m["offset"].ports[1].face.apply((0,0,100)),1e-8)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out",type=Path,help="Новая внешняя директория для журнала и JSON")
    args = parser.parse_args()
    out = Results()
    s = fixture()
    test_data(s,out)
    test_math(out)
    test_models(s,out)
    test_zones(out)
    if args.out:
        if args.out.resolve().is_relative_to(ROOT):
            parser.error("Запись результатов внутрь проекта запрещена")
        args.out.mkdir()
        for filename, text in (("04_results.json",codec.dumps(s)),("minimal.json",codec.dumps(minimal(s))),
                               ("tests.json",json.dumps(out.rows,ensure_ascii=False,allow_nan=False,indent=2))):
            (args.out/filename).write_text(text,encoding="utf-8")
    failures = [r for r in out.rows if r["status"]!="PASS"]
    for row in failures:
        print(row)
    print(VERSION, "Python",platform.python_version(), "PASS",len(out.rows)-len(failures),
          "FAIL",len(failures),"SKIP",0)
    if failures:
        raise SystemExit(1)


if __name__=="__main__":
    main()
