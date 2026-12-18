"""Входной шлюз. Запускается до импорта решателя."""
from dataclasses import replace
from scripts.v2_09_b import codec
from scripts.v2_09_b.frames import Pose, I
from scripts.v2_09_b.gate import VERSION, validate, resolve, strict, edit_row
from .fixtures import B, ref
from .run import Results, minimal


class Log(Results):
    def case(self, *args, **kw):
        super().case(*args, **kw)
        self.rows[-1]["schema"] = VERSION

    def finish(self):
        failed = [r for r in self.rows if r["status"] != "PASS"]
        for r in failed:
            print(r)
        print(VERSION, "PASS", len(self.rows)-len(failed), "FAIL", len(failed), "SKIP", 0)
        if failed:
            raise SystemExit(1)


def changed(s, key, **kw):
    return replace(s, fields=tuple(replace(f, **kw) if f.ref == key else f for f in s.fields))


def bench(s):
    i = next(i for i in s.instances if i.state == "series60")
    _, p = s.parameters(i)
    r = next(f for f in s.fields if f.ref == ref("D01-001.row_B_z"))
    row = replace(r, ref=ref("series60.row_B_z"), source=p["H"].source,
                  state=i.state, locator="E/H-sB", inputs=(p["H"].ref, p["sB"].ref))
    return replace(s, fields=s.fields+(row,), instances=(replace(i, fields=i.fields+(row.ref,)),))


def gate():
    log = Log()
    case, bad = log.case, log.bad
    folder = B/"implementation_v2_09_b2"
    for file in ("minimal.json", "04_results.json"):
        data = (folder/file).read_bytes()
        s = codec.loads(data)
        case("P01", "Исходный JSON и все ссылки", file, True,
             lambda: len(validate(s)) == len(s.instances) and codec.dumps(s).encode() == data)
    small = minimal(s)
    for recipe, family in (("nonsense","T01"), ("plain","ZZ"), ("plain","D01")):
        extra = replace(small.templates[0], ref=("tpl:extra",1), recipe=recipe, family="family:"+family)
        bad("P01", "Неактивный шаблон", (recipe, family),
            lambda: validate(replace(small, templates=small.templates+(extra,))))
    i, = small.instances
    models = validate(small)
    m = models[i.ref]
    k = i.key("port","start")
    g = "local:body"
    for kind, name in (("port","start"), ("region","tube")):
        case("P02","Разрешение",kind,name,
             lambda: resolve(models,i.ref,i.key(kind,name),kind,g).id)
    for label, db, key, kind, group, used in (
        ("ghost", models, i.key("port","ghost"), "port", g, ()),
        ("чужой", models, (("inst:open",1),*k[1:]), "port", g, ()),
        ("версия", models, ((i.ref[0],2),*k[1:]), "port", g, ()),
        ("вид", models,k,"region",g,()),
        ("группа",models,k,"port","local:foot",()),
        ("дубли",{i.ref:replace(m,ports=m.ports*2)},k,"port",g,()),
        ("удаление",{},k,"port",g,()),
        ("занятость",models,k,"port",g,(k,)),
        ("нет региона",models,i.key("region","ghost"),"region",g,())):
        bad("P02",label,key,lambda:resolve(db,i.ref,key,kind,group,used))

    row = ref("D01-001.row_B_z")
    case("P03","Исходный R","H60 sB5",55,
         lambda: dict(validate(s)[("inst:D01-001",1)].metrics)["screw_rows"][1])
    bad("P03","Несогласованный R","99",lambda:validate(changed(s,row,value=99)))
    bad("P03","Разрыв","H:2",lambda:validate(changed(s,row,inputs=(("field:D01-001.H",2),))))
    bad("P03","Цикл","H → row → H",lambda:validate(changed(s,ref("D01-001.H"),grade="R",inputs=(row,))))
    bad("P03","Подмена базы","sB",lambda:validate(changed(s,ref("D01-001.sB"),bases=("x","y"))))
    bad("P03","Не пересчитывать M","A",lambda:edit_row(s,("inst:D01-001",1),70))
    e = bench(s)
    new = edit_row(e,e.instances[0].ref,70)
    case("P03","Новая версия E, 70−5","60→70", (60,55,70,65,2,2),
         lambda:tuple(next(f.value for f in new.fields if f.ref==("field:series60."+q,n))
                      for n in (1,2) for q in ("H","row_B_z"))+
                      (new.instances[0].ref[1],new.fields[-1].ref[1]))
    bad("P03","Старая зависимость","H2 R1",lambda:validate(replace(new,instances=(
        replace(new.instances[0],fields=new.instances[0].fields[:-1]+(ref("series60.row_B_z"),)),))))
    bad("P03","Нет функции","H_total",lambda:validate(changed(e,e.fields[-1].ref,quantity="H_total")))
    case("P03","method не исполняется","текст",1,
         lambda:len(validate(changed(e,e.fields[-1].ref,method="1 / 0"))))
    case("P03","Противоречия G01","обмер A", (32,31,12,13),
         lambda:tuple(next(f.value for f in new.fields if f.ref==ref("G01-001."+q))
                      for q in ("H","chain_sum","H_minus_Zp","Hp")))
    diag = ((1+4e-11,0,0),I[1],I[2])
    a, b = Pose(diag), Pose(diag)
    for label, p in (("a",a),("b",b)):
        bad("P04","Строгий импорт "+label,diag,lambda:strict(p))
    bad("P04","Отказ композиции B.2",diag,lambda:a.compose(b))
    bad("P04","Отражение","det−1",lambda:strict(Pose(((-1,0,0),I[1],I[2]))))
    def chain():
        step = strict(Pose.rotation((0,0,1),0.1,(0,0,0.25)))
        p = Pose()
        for _ in range(3600):
            p = p.compose(step)
        return p
    case("P04","Длинная цепь R","3600 × 0.1°",I,lambda:chain().R,1e-10)
    case("P04","Длинная цепь t","3600 × 0.25",(0,0,900),lambda:chain().t,1e-8)
    case("P04","Повтор из входов","100 × 36 × 10°",1,
         lambda:len({short_chain() for _ in range(100)}))
    log.finish()
    return log.rows


def short_chain():
    p = Pose()
    for _ in range(36):
        p = p.compose(strict(Pose.rotation((1,2,3),10)))
    return p


if __name__ == "__main__":
    gate()
