"""Run from the repository root with Python -B. Each stage has its own output directory."""
import argparse
import json
import math
import os
from pathlib import Path
import sys
from dataclasses import replace

SOURCE = Path(__file__).resolve()
ROOT = SOURCE.parents[2]
sys.path.insert(0, str(ROOT))
from run_c2 import fixture
from scripts.opt01_runner import Runner, Step
from scripts.v2_09_c import adaptive as ad, pose

DEFAULT = Path("/home/dev/nakladka-catalogs/c2_l12")
S = ad.Sweep()


def cases():
    f = fixture()
    turn = pose.Pose.rotation((0, 0, 1), 15)
    partial = replace(f, selection=(pose.M1, pose.M3),
                      bindings=(replace(f.bindings[0], local=None), *f.bindings[1:]))
    return {
        "standard": (f, S),
        "offset": (replace(f, obstacle=turn.compose(f.obstacle)), S),
        "limited": (f, replace(S, budget=2)),
        "partial": (partial, replace(S, budget=3)),
        "unknown": (replace(f, joint=replace(f.joint, frame=None)), S),
        "moved": (replace(f, placement=pose.Pose.rotation((1, 0, 0), 90, (13, -7, 5))), S),
        "far": (replace(f, obstacle=pose.Pose(t=(200, 0, 0))), S),
    }


def save(name, value):
    Path(name).write_text(json.dumps(value, allow_nan=False, sort_keys=True, indent=2)+"\n")


def verify(records):
    checks = []

    def check(name, value):
        checks.append(dict(name=name, passed=bool(value)))

    for name, (base, spec) in cases().items():
        v = ad.summary(records[name], base, spec)
        angles = v["anglesDeg"]
        check(name+"/current", v["freshness"]=="current")
        check(name+"/limits", v["poses"]==len(set(angles))<=spec.budget and
              angles==sorted(angles) and angles[0]==spec.start and angles[-1]==spec.end)
        check(name+"/scope", v["motion"]==v["realStatus"]=="unknown")
        check(name+"/partition", all(
            [(i["startDeg"],i["endDeg"]) for i in v["intervals"] if i["pair"][1]==mid]
            ==list(zip(angles,angles[1:])) for mid in base.selection))
        check(name+"/resolution", all(i["stop"]!="resolution" or
              i["endDeg"]-i["startDeg"]<=spec.resolution for i in v["intervals"]))
        if name in ("standard","offset","moved"):
            shift = 15 if name=="offset" else 0
            # Separating axes for the two equal 4 mm squares at radius 40:
            # 40 sin(t) = 2(1 + cos(t) + sin(t)), hence tan(t/2)=1/19.
            t = math.degrees(2*math.atan(1/19))
            brackets = [i for i in v["intervals"] if i["transition"]]
            check(name+"/brackets", len(brackets)==2 and all(
                i["startDeg"] < limit < i["endDeg"] and i["stop"]=="resolution"
                for i,limit in zip(brackets,(shift-t,shift+t))))
            check(name+"/overlap", all((r["assessment"]=="penetration")==
                  (abs(r["angleDeg"]-shift)<t) for r in v["rows"]))
            check(name+"/exact-only", all(
                r["assessment"]==r["status"] or
                (r["angleDeg"]==shift and r["status"]=="unknown"
                 and r["basis"]=="exact-identical-boxes" and r["reason"])
                for r in v["rows"]))
            check(name+"/minimum", v["minimumObserved"]["boundsMm"]==[0,0]
                  and not v["allSamplesClear"] and not v["budgetExhausted"])
            check(name+"/adaptive", v["poses"]<121 and all(
                i["endDeg"]<=shift-t or i["startDeg"]>=shift+t
                for i in v["intervals"] if i["stop"]=="pruned"))
            if shift:
                check("offset/free midpoint", any(r["angleDeg"]==0 and r["status"]=="clear"
                                                   for r in v["rows"]))
        elif name=="limited":
            check(name+"/unresolved", v["poses"]==2 and v["allSamplesClear"] and
                  v["budgetExhausted"] and v["intervals"][0]["stop"]=="budget")
        elif name=="partial":
            check(name+"/retained", v["coverage"]=="partial" and len(v["conflicts"])==1
                  and v["conflicts"][0]["angleDeg"]==0 and not v["allSamplesClear"])
        elif name=="unknown":
            check(name+"/missing", v["minimumObserved"] is None and v["coverage"]=="unknown"
                  and not v["allSamplesClear"] and v["poses"]==2)
        elif name=="far":
            check(name+"/skip", v["poses"]==2 and v["intervals"][0]["stop"]=="pruned")
    f = fixture()
    rec = records["standard"]
    for name, record, base, spec in (
        ("revision",rec,replace(f,rev=2),S), ("budget",rec,f,replace(S,budget=63)),
        ("damage",dict(rec,data=dict(rec["data"],conflicts=[])),f,S),
        ("threshold",rec,replace(f,q=2),S)):
        v = ad.summary(record,base,spec)
        check(name, v["freshness"]=="stale" and not v["rows"] and not v["allSamplesClear"])
    for args in (dict(start=30),dict(budget=True),dict(budget=1),dict(end=float("inf")),
                 dict(resolution=0),dict(start=-360,end=360)):
        try:
            ad.Sweep(**args)
        except ValueError:
            check(str(args),True)
        else:
            check(str(args),False)
    failed = [c["name"] for c in checks if not c["passed"]]
    save("results.json", dict(checks=checks, failed=failed, total=len(checks)))
    if failed:
        raise RuntimeError(failed)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=("start","resume","status","A","B"))
    parser.add_argument("--out",type=Path,default=DEFAULT)
    args = parser.parse_args()
    if args.mode=="A":
        save("samples.json",{k:ad.evaluate(*v) for k,v in cases().items()})
        return 0
    if args.mode=="B":
        verify(json.loads((Path(os.environ["OPT01_PREVIOUS"])/"samples.json").read_text()))
        return 0
    sources = {SOURCE, SOURCE.with_name("run_c2.py")}
    for m in tuple(sys.modules.values()):
        p = getattr(m,"__file__",None)
        if p and Path(p).resolve().is_relative_to(ROOT/"scripts"):
            sources.add(Path(p).resolve())
    steps = [Step(n,(sys.executable,"-B",str(SOURCE),n),tuple(sorted(sources)),(),(out,),60)
             for n,out in (("A","samples.json"),("B","results.json"))]
    runner = Runner(args.out,steps)
    result = runner.status() if args.mode=="status" else runner.run(args.mode)
    print(json.dumps(result))
    return int(result["state"]!="complete")


if __name__=="__main__":
    sys.exit(main())
