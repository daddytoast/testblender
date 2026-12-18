"""H02. Run on a reopened E board in Blender 5.1.2 with -- OUT E_DIR PARTIAL_DIR."""
from dataclasses import asdict, replace
from math import dist
from pathlib import Path
import sys
import bpy

sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from scripts.v2_09_b import bridge5 as bridge, clearance4 as static, shell_reader as reader
from scripts.v2_09_b import diagnostics_scene as ds, snapshot
from scripts.v2_09_b.codec import parse
from scripts.v2_09_b.frames import Pose
from scripts.v2_09_b.snapshot import encode, digest
from tests.v2_09_b.test_b3 import manual, functions
from tests.v2_09_b.test_b4 import select, part, Box
from tests.v2_09_b.test_b5 import bench_frame, functional_frame, query

BASE = Path("/home/dev/nakladka-catalogs/implementation_v2_09_b5")
OLD = BASE/"scenes/E"
G = [14.423560177585426,14.423560177585427]  # independent audit
rows = []
documents = {}


def store(data):
    key = digest(data)
    documents[key] = data
    return key


def case(name,expected,observed,inputs,reason):
    assert observed==expected,(name,expected,observed)
    assert not any(row["id"]=="H02."+name for row in rows)
    rows.append(dict(id="H02."+name,expected=expected,observed=observed,inputs=inputs,
                     reason=reason,status="PASS"))


def refusal(name,fn,inputs,reason):
    try:
        fn()
    except ValueError as exc:
        case(name,"reject","reject",inputs,reason)
        rows[-1].update(error=str(exc),g=None,b=None)
    else:
        raise AssertionError("accepted "+name)


def inputs(q,records,frame):
    return dict(query=store(asdict(q)),records=[store(parse(t)) for t in records],
                registration=store(asdict(frame)) if frame else None)


def calculate(name,q,records,frame,expected):
    data = inputs(q,records,frame)
    result,proof = bridge.export(q,records,frame)
    data.update(result=store(parse(result)),proof=store(parse(proof)))
    assert static.loads(result)==q
    if frame:
        assert bridge.registration_loads(encode(asdict(frame)))==frame
    assert bridge.check(result,proof,records,q,frame)=="current"
    pairs = parse(result)["pairs"]
    # Each tuple is scope, model status, g. All intervals and witnesses are retained.
    actual = [(p["coordinate_scope"],p["raw"]["modelStatus"],p["raw"]["g"]["bounds"]) for p in pairs]
    case(name,expected,actual,data,"registered comparison or graph scope, replay current")
    for p in pairs:
        assert p["stop"] is None
        for key in ("g","b","b_surface"):
            metric = p["raw"][key]
            if not metric or metric["bounds"] is None:
                continue
            assert p["search_complete"]
            w = metric["witness"]
            lo,hi = metric["bounds"]
            assert w["scope"]==p["coordinate_scope"]
            assert lo-1e-10 <= dist(w["a"],w["b"]) <= hi+1e-10
    return result,proof


def run(e,partial):
    assert bpy.app.version==(5,1,2) and __debug__
    assert ds.fingerprint()==(e/"content.json").read_text()
    project = snapshot.start(manual())
    frame = bench_frame(project)
    q = static.loads((OLD/"resolved.static.json").read_text())
    t = (OLD/"wall.reader.json").read_text()
    wall = next(o for o in bpy.context.scene.objects if o["b5_id"]=="wall")
    assert ds.read(wall)==t and q.assembly==static.graph(project)
    direct = (t,)
    baseline = [("world","clear",G)]
    result,proof = calculate("original",q,direct,frame,baseline)
    source = inputs(q,direct,frame)
    assert result==(OLD/"resolved.static.json").read_text()==(e/"resolved.static.json").read_text()
    assert proof==(e/"resolved.binding.json").read_text()
    legacy = (OLD/"resolved.binding.json").read_text()
    refusal("legacy",lambda:bridge.check(result,legacy,direct,q,frame),
            dict(source,legacy=store(parse(legacy))),"old proof lacks registration")

    def bad(name,reason,qx=q,records=direct,fx=frame):
        refusal(name,lambda:bridge.export(qx,records,fx),inputs(qx,records,fx),reason)

    def test_live(name,qx,records,fx,expect):
        def check():
            return bridge.check(result,proof,direct,qx,frame,current_records=records,
                                current_registration=fx)
        payload=dict(old=source,live=inputs(qx,records,fx))
        if expect=="reject":
            refusal(name,check,payload,"live registration or inputs mismatch")
        else:
            case(name,expect,check(),payload,"full live query and binding")

    bad("missing","no registration",fx=None)
    bad("empty","empty Ref",fx=replace(frame,ref=("",1)))
    bad("foreign","unrelated frame",fx=replace(frame,ref=("frame:other",1)))
    bad("revision","other frame revision",fx=replace(frame,ref=("frame:E",2)))
    bad("bool","bool is not a revision",fx=replace(frame,ref=("frame:E",True)))
    bad("unsupported","unknown contract",fx=replace(frame,version="frame/0"))
    bad("evidence","missing evidence",fx=replace(frame,source=""))
    bad("units","incorrect physical units",fx=replace(frame,unit="BU"))
    bad("anchor","wrong graph datum",fx=replace(frame,anchor=("inst:open",1)))
    bad("scope","relative declaration",fx=replace(frame,scope="relative"))
    bad("transform","unimplemented translation",fx=replace(frame,world_from_graph_mm=Pose(t=(30,0,0))))
    bad("duplicate","duplicate registered member",fx=replace(frame,members=frame.members*2))
    bad("duplicateReader","same reader supplied twice",records=direct*2)
    bad("member","no recorded owner",fx=replace(frame,members=()))
    bad("graphRef","other assembly",fx=replace(frame,graph=(("asm:alien",1),frame.graph[1])))
    bad("graphRevision","other revision",fx=replace(frame,graph=(("asm:bench",2),frame.graph[1])))
    bad("graphDigest","other graph",fx=replace(frame,graph=(frame.graph[0],"0"*64)))
    bad("graphDocument","graph/3 digest mismatched to serialized inputs",
        qx=replace(q,assembly=replace(q.assembly,document=static.graph(snapshot.start(functions())).document)))
    bad("invertedUnregistered","order does not waive registration",qx=replace(q,first=q.second,second=q.first),fx=None)
    refusal("duplicateFrameKey",lambda:bridge.registration_loads('{"ref":null,'+encode(asdict(frame))[1:]),
            source,"duplicate JSON key")
    for label,pose in (("plus30",Pose(t=(30,0,0))),("plus100",Pose(t=(100,0,0))),
                       ("rotateTranslate",Pose(((0,-1,0),(1,0,0),(0,0,1)),(9,2,-7))),
                       ("ordinary42",Pose.rotation((0,0,1),42,(9,2,-7)))):
        d=reader.unpack(t)["inputs"]
        d["basis_BU"]=asdict(pose)
        tx=reader.pack(parse(encode(d)))
        qx=replace(q,first=(bridge.stand(tx,"shell"),))
        bad(label,"unregistered reader change",qx,(tx,))
        bad(label+".claim","nonidentity unsupported even with matching claim",qx,(tx,),
            replace(frame,basis_BU=pose))
        bad(label+".audit","original B.5 call without registration",replace(q,first=(bridge.stand(tx),)),(tx,),None)
        test_live(label+".live",qx,(tx,),frame,"reject")
    for name,value in (("scene",["scene:other",1]),("scene",["scene:E",2]),
                       ("scale",.01),("system","NONE"),("source","unrelated valid source")):
        d=reader.unpack(t)["inputs"]
        d[name]=value
        tx=reader.pack(d)
        bad("wrong."+name+("Rev" if name=="scene" and value[1]==2 else ""),
            "valid reader with different provenance",replace(q,first=(bridge.stand(tx,"shell"),)),(tx,))
    # Alter both checksums consistently. The authority is still the separate fixture.
    fake=parse(proof)
    fake["registration"]["source"]="self declared replacement"
    fake["frame_sha"]=digest(fake["registration"])
    del fake["sha256"]
    fake["sha256"]=digest(fake)
    refusal("rehashedProof",lambda:bridge.check(result,encode(fake),direct,q,frame),
            dict(source,forged=store(fake)),"independent registration disagrees")
    # This is a complete, replayable binding for a different declaration.
    other_authority=bridge.registration_loads(encode(fake["registration"]))
    assert bridge.export(q,direct,other_authority)==(result,encode(fake))
    test_live("proofOrigin",q,direct,replace(frame,world_from_graph_mm=Pose(t=(100,0,0))),"reject")
    test_live("newSource",q,direct,replace(frame,source="new E survey of the same datum"),"stale")
    test_live("liveRecords",q,(),frame,"reject")
    test_live("liveScale",q,direct,replace(frame,scale=.01),"reject")
    edited=snapshot.edit(project,replace(project.current.inputs,budget=9999))
    assert edited.current.ref!=project.current.ref
    revised=replace(q,assembly=static.graph(edited))
    test_live("liveGraphMismatch",revised,direct,frame,"reject")
    test_live("liveGraph",revised,direct,bench_frame(edited),"stale")
    calculate("newGraph",revised,direct,bench_frame(edited),baseline)

    calculate("reverse",replace(q,first=q.second,second=q.first),direct,frame,baseline)
    core=(e/"core.reader.json").read_text()
    both=(t,core)
    for label in ("coreGap","surface1","screwWall","earWall"):
        old_result=(OLD/(label+".static.json")).read_text()
        old_proof=(OLD/(label+".binding.json")).read_text()
        records=tuple((e/(link["key"][0][0][5:]+".reader.json")).read_text()
                      for link in parse(old_proof)["links"])
        original_q=static.loads(old_result)
        case("direct."+label,"current",bridge.check(old_result,old_proof,records,original_q),
             dict(inputs(original_q,records,None),result=store(parse(old_result)),proof=store(parse(old_proof))),
             "unchanged direct material, conflict or open subset")
    fm=bench_frame(project,("wall","core"))
    multi=replace(q,first=q.first+(bridge.stand(core),),second=q.second+(select("open","neck"),))
    # wall/core versus tube/neck: radial gap, neck ends on lower rim plane,
    # core inside the tube envelope, axial gap to the neck of 10 mm.
    pair_result,pair_proof=bridge.export(multi,both,fm)
    pairs=parse(pair_result)["pairs"]
    case("multi",["clear","clear","penetration","clear"],[p["raw"]["modelStatus"] for p in pairs],
         dict(inputs(multi,both,fm),result=store(parse(pair_result)),proof=store(parse(pair_proof))),
         "four pairs in shared anchored world")
    assert pairs[0]["raw"]["g"]["bounds"]==G and all(p["search_complete"] for p in pairs)
    assert pairs[2]["raw"]["g"]["bounds"]==[0,0] and pairs[2]["raw"]["b"]["bounds"][0]>0
    assert all(p["coordinate_scope"]=="world" for p in pairs)
    assert bridge.check(pair_result,pair_proof,both,multi,fm)=="current"
    bad("multiIncomplete","second owner missing from declaration",multi,both,frame)
    shifted=reader.unpack(core)["inputs"]
    shifted["basis_BU"]["t"]=[1,0,0]
    other=reader.pack(shifted)
    bad("multiDifferent","readers do not share basis",
        replace(multi,first=q.first+(bridge.stand(other),)),(t,other),fm)

    wall.name="another display name"
    wall.color=(.5,.4,.8,1)
    wall.select_set(True)
    camera=bpy.data.objects.new("Camera",bpy.data.cameras.new("Camera"))
    bpy.context.scene.collection.objects.link(camera)
    bpy.context.scene.camera=camera
    camera.rotation_euler.z=.4
    bpy.context.view_layer.update()
    test_live("appearance",q,(ds.read(wall),),frame,"current")
    wall.location.x=30
    bpy.context.view_layer.update()
    moved=ds.read(wall)
    qx=replace(q,first=(bridge.stand(moved,"shell"),))
    calculate("physical",qx,(moved,),frame,[("world","penetration",[0,0])])
    assert reader.unpack(moved)["proof"]["raw_sha"]==reader.unpack(t)["proof"]["raw_sha"]
    assert reader.unpack(moved)["inputs"]["basis_BU"]==reader.unpack(t)["inputs"]["basis_BU"]
    test_live("physicalStale",qx,(moved,),frame,"stale")
    test_live("physicalOldQuery",q,(moved,),frame,"reject")
    # Change BU coherently, preserving Blender world axes and origin.
    wall.location.x=0
    units=bpy.context.scene.unit_settings
    scale=units.scale_length
    units.system="NONE"
    wall.scale=(scale,)*3
    wall.location.z*=scale
    bpy.context.view_layer.update()
    converted=ds.read(wall)
    other_query=replace(q,first=(bridge.stand(converted,"shell"),))
    other_frame=replace(frame,system="NONE")
    converted_result,converted_proof=bridge.export(other_query,(converted,),other_frame)
    p=parse(converted_result)["pairs"][0]
    distances=p["raw"]["g"]["bounds"]
    case("newUnits",["clear",True],[p["raw"]["modelStatus"],max(abs(a-b) for a,b in zip(G,distances))<5e-6],
         dict(inputs(other_query,(converted,),other_frame),result=store(parse(converted_result)),
              proof=store(parse(converted_proof)),tolerance_mm=5e-6,reference=G),
         "BU rescaled coherently; float32 transform")
    assert p["search_complete"] and bridge.check(converted_result,converted_proof,(converted,),
                                                other_query,other_frame)=="current"
    test_live("unitsStale",other_query,(converted,),other_frame,"stale")
    bad("unitsNotUpdated","new scene units need new registration",other_query,(converted,),frame)

    # Relative graph-only results keep their own scope; no world injection.
    unanchored=snapshot.start(replace(functions(),anchors=()))
    rel=static.graph(unanchored)
    a=select("open","tube")
    b=select("open","neck")
    rq=query("relative",a,b,assembly=rel)
    rr,rp=bridge.export(rq,())
    relative=parse(rr)["pairs"][0]
    assert bridge.check(rr,rp,(),rq)=="current"
    case("relative",["relative",["inst:open",1],"relative"],
         [relative["coordinate_scope"],relative["root"],relative["raw"]["g"]["witness"]["scope"]],
         dict(inputs(rq,(),None),result=store(parse(rr)),proof=store(parse(rp))),"same free root")
    roots=query("roots",a,select("R01-001","section.1","foot"),assembly=rel)
    calculate("roots",roots,(),None,[(None,"unknown",None)])
    bad("freeRoot","anchor missing",replace(q,assembly=rel),direct,bench_frame(unanchored))
    g=snapshot.start(functions(None))
    foot=select("R01-001","section.1","foot")
    bad("otherRoot","selected group has no world pose",
        replace(q,second=(foot,),assembly=static.graph(g)),direct,bench_frame(g))
    partial_data=parse((partial/"diagnostics.json").read_text())
    real=snapshot.loads((partial/"assembly.graph.json").read_text())
    case("partial",[None]*6,[real.current.result.chosen]+[partial_data[k] for k in
         ("poses","length","phase","depth","chosen")],dict(board="partial",graph=real.current.digest),
         "unresolved T01-002 and V01-001")
    for name in ("T01-002.head","V01-001.body"):
        display=(partial/(name+".reader.json")).read_text()
        refusal("display."+name,lambda:bridge.stand(display),dict(reader=store(parse(display))),
                "display offsets are outside material coordinates")
    stop=part("stop",Box((2,4,4)),(48,0,15))
    guide=query("guide",select("P01-001","thread"),stop,assembly=static.graph(g))
    fg=functional_frame(stop,project=g)
    calculate("missingGuide",guide,(),fg,[(None,"unknown",None)])
    bad("standMissing","stand + graph requires registration",guide,(),None)
    bad("standChanged","stand pose differs from registered placement",
        replace(guide,second=(replace(stop,pose=Pose()),)),(),fg)
    access=part("access",Box((14,8,8)),(49,0,15),role="access")
    button_text=(BASE/"data/functional/button0.reader.json").read_text()
    button=bridge.stand(button_text)
    btn=query("button",(button,access),stop,q_button=0)
    fb=functional_frame(stop,0,access)
    bad("standReader","stand + reader requires registration",btn,(button_text,),None)
    bad("standAbsent","one stand omitted",btn,(button_text,),replace(fb,stands=fb.stands[:1]))
    bad("standRepeat","duplicate independent stand",btn,(button_text,),replace(fb,stands=fb.stands[:1]*2))
    refusal("buttonBypass",lambda:bridge.button(btn,{0:button}),inputs(btn,(button_text,),None),
            "functional helper also validates placement")
    case("button","blocked",bridge.button(btn,{0:button},(button_text,),fb),
         inputs(btn,(button_text,),fb),"registered E access volume intersects stop")


if __name__=="__main__":
    out,e,partial=map(Path,sys.argv[sys.argv.index("--")+1:])
    out.mkdir()
    run(e,partial)
    for name,data in (("cases",rows),("documents",documents)):
        with (out/(name+".json")).open("x") as f:
            f.write(encode(data))
    print("H02 PASS",len(rows),flush=True)
