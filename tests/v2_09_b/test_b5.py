"""Blender 5.1.2 -b --factory-startup --offline-mode --python-exit-code 1 -P ... -- MODE OUT"""
import sys, time, resource, math, csv, json, os
from pathlib import Path
from dataclasses import replace, asdict
import bpy
import numpy as np
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))
sys.path.insert(1,str(Path.cwd()/"scripts"))
from scripts.v2_09_b import shell_reader as reader, bridge5, clearance4 as static, mesh4, snapshot
from scripts.v2_09_b.codec import parse
from scripts.v2_09_b.frames import Pose
from scripts.v2_09_b.shapes import Box, Cylinder, Tube
from scripts.v2_09_b.snapshot import digest, encode

rows = []
t0 = time.monotonic()


def stage(name):
    print(name, "elapsed_s", time.monotonic()-t0, "maxrss_KiB",
          resource.getrusage(resource.RUSAGE_SELF).ru_maxrss, flush=True)


def save(name, value):
    with (out/name).open("x", encoding="utf-8") as f:
        f.write(value if isinstance(value,str) else encode(value))


def test(name, expected, actual, inputs, basis, tol=None):
    ok = expected==actual if tol is None else np.allclose(expected,actual,atol=tol,rtol=0)
    assert ok,(name, expected, actual)
    assert all(r["id"]!=name for r in rows)
    rows.append(dict(id=name,expected=expected,observed=actual,inputs=inputs,basis=basis,
                     tolerance=tol,status="PASS"))


def obj_for(name,m,t=(0,0,0)):
    data = bpy.data.meshes.new(name)
    data.from_pydata(m.vertices,[],m.faces)
    data.update()
    o = bpy.data.objects.new(name,data)
    bpy.context.scene.collection.objects.link(o)
    o.location=t
    o["b5_id"]=name
    o["revision"]=1
    bpy.context.view_layer.update()
    return o


def capture(o,key,**kwargs):
    bpy.context.view_layer.update()
    kwargs.setdefault("source","E constructed positive")
    kwargs.setdefault("kind","positive")
    return reader.read(o,key,**kwargs)


def query(name,a,b,**kw):
    return static.Query(("check:"+name,1),a if type(a)==tuple else (a,),
                        b if type(b)==tuple else (b,),budget=kw.pop("budget",200000),**kw)


def bench_frame(project, members=("wall",)):
    # Independent construction plan. The fixed p anchor is the scene origin.
    provenance={"wall":("shell","E hollow 16-gon, original four FACE regions"),
                "core":("positive","E solid rod")}
    return bridge5.Registration(("frame:E",1),
        "E manual / fixed p datum at Blender world origin, XYZ aligned, mm",
        ("scene:E",1),"METRIC",float(np.float32(.001)),
        tuple((("inst:"+key,1),*provenance[key]) for key in members),
        (project.current.ref,project.current.digest),("inst:p",1),())


def functional_frame(stop,press=None,access=None,project=None):
    def placement(body):
        return body.key,digest(asdict(body))
    if project:
        return bridge5.Registration(("frame:guide",1),
            "E guide stop in anchored p world, missing valve pose remains unknown",
            None,None,None,(),(project.current.ref,project.current.digest),("inst:p",1),
            (placement(stop),))
    return bridge5.Registration(("frame:function",1),
        "E button and independent stop/access share synthetic XYZ datum, q="+str(press),
        ("scene:function",1),"METRIC",float(np.float32(.001)),
        ((("inst:button",1),"positive","E L01 state "+str(press)),),
        None,None,(placement(stop),placement(access)))


def record(q,records=(),verify=True,registration=None):
    label = q.ref[0][6:]
    result,proof = bridge5.export(q,records,registration)
    if registration:
        save(label+".frame.json",asdict(registration))
    save(label+".static.json",result)
    save(label+".binding.json",proof)
    if verify:
        assert bridge5.check(result,proof,records,q,registration)=="current"
    return parse(result)["pairs"][0]


def metric(p,name="g"):
    return p["raw"][name]["bounds"]


def real():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    s = bpy.context.scene
    s.unit_settings.system="METRIC"
    s.unit_settings.scale_length=.001
    assert bpy.ops.preferences.addon_install(filepath=str(Path.cwd()/"builds/nakladka_v2_08_addon.zip"))=={"FINISHED"}
    assert bpy.ops.preferences.addon_enable(module="nakladka_v2")=={"FINISHED"}
    import nakladka_v2 as addon
    assert Path(addon.__file__).resolve().is_relative_to(Path(os.environ["BLENDER_USER_RESOURCES"]))
    s.nakladka_params.length=300
    s.nakladka_params.shell_enabled=True
    assert bpy.ops.nakladka.create()=={"FINISHED"}
    shell=bpy.context.active_object
    settings=shell.nakladka_params
    settings.auto=False
    shell.scale=(-1,1,1)
    def read_shell():
        return capture(shell,"actual",source="V208 ZIP generated digital copy",kind="V208",side=settings.side)
    plate=obj_for("plate",mesh4.triangulate(("mesh:plate",1),Box((4,400,900))),(102,0,0))
    def read_plate():
        return capture(plate,"plate",source="E slab with fixed local ports")
    ports=dict(A=[-2,0,0],B=[2,0,0],frame="plate local BU")
    params={}
    for i,x in enumerate((360,380)):
        settings.maximum=x
        bpy.context.view_layer.update()
        assert bpy.ops.nakladka.update()=={"FINISHED"}
        assert bpy.ops.nakladka.check_shell()=={"FINISHED"}
        params[str(i)]={k:getattr(settings,k) for k in addon.VALUES}
        text=read_shell()
        doc=parse(text)
        p=doc["proof"]
        name="real"+str(i)
        save(name+".reader.json",text)
        stage(name+" read "+str(p))
        a=bridge5.stand(text,"shell")
        test("I04.parity"+str(i),[True]*5,[p["determinant"]<0,p["det_ML"]>0,
             p["signed_mm3"]>0,p["winding"]=="original 012",len(a.shape.faces)<=60000],
             name,"M L preserves winding, positive material volume")
        stage("start validation "+str(len(a.shape.faces)))
        topology=mesh4.validate_mesh(a.shape)[0]
        stage("validation "+topology)
        assert topology=="valid"
        vv=mesh4.world(a.shape,Pose())
        vv=mesh4.scaled(vv,mesh4.scale_for(vv))
        tris=[mesh4.Triangle(vv,f) for f in a.shape.faces]
        stage("start BVH")
        tree=mesh4.Tree(tris,list(range(len(tris))))
        stage("BVH "+str(tree.count))
        del tree,tris,vv
        for offset in ((0,) if i==0 else (0,10)):
            plate.location.x=102+offset
            plate_text=read_plate()
            b=bridge5.stand(plate_text)
            label=name+"x"+str(offset)
            q=query(label,a,b)
            if i==0:
                baseline=(p["raw_sha"],plate_text,q)
                save("plate.reader.json",plate_text)
            elif not offset:
                test("I05.rebuild",[True,True,"stale"],[p["raw_sha"]!=baseline[0],
                     plate_text==baseline[1],static.validity((out/"real0x0.static.json").read_text(),
                     replace(q,ref=baseline[2].ref))],["real0","real1","plate","parameters"],
                     "only maximum changed, unchanged slab and ports")
            else:
                save("moved.reader.json",plate_text)
                assert read_shell()==text
            stage("start pair "+label)
            pair=record(q,(text,plate_text))
            stage("pair replay "+label)
            xyz=np.asarray(a.shape.vertices)
            assert abs(xyz[:,1]).max()<199 and abs(xyz[:,2]).max()<449
            # Plane distance from the extreme vertex under this actual M.
            expected=(100+offset+min(v[0] for v in doc["inputs"]["raw"]["vertices"]))*p["k_mm_BU"]
            test("I05."+label,[expected]*2,metric(pair),label,
                 "support along X, projection is inside slab face",1e-10)
            assert pair["search_complete"] and pair["raw"]["modelStatus"]=="clear"
            if i and not offset:
                base=metric(pair)[0]
            if offset:
                test("I05.displacement",10*p["k_mm_BU"],metric(pair)[0]-base,
                     ["real1x0","real1x10"],"parallel slab translation",1e-10)
    settings.thickness=5.5
    status=bpy.ops.nakladka.update()
    test("I05.cancel",["CANCELLED",5.5,3,True],[next(iter(status)),settings.thickness,
         shell.data["thickness_mm"],read_shell()==text],params,"failed rebuild keeps old mesh")
    save("parameters.json",dict(builds=params,ports=ports))
    assert bpy.ops.preferences.addon_disable(module="nakladka_v2")=={"FINISHED"}


def main():
    global out
    mode,path,*args=sys.argv[sys.argv.index("--")+1:]
    out=Path(path)
    out.mkdir()
    assert bpy.app.version==(5,1,2) and __debug__
    globals()[mode](*args)
    assert rows
    save("cases.json", rows)
    stage("PASS "+str(len(rows)))


def matrix96():
    from calf_shell import build, mesh_obj, CASES08
    from prosthesis_axis import Axis, minimum, sdf_gradient
    from mathutils.bvhtree import BVHTree
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene=bpy.context.scene
    scene.unit_settings.system="METRIC"
    scene.unit_settings.scale_length=.001
    source=list(csv.DictReader((Path.cwd()/"renders/V2_09/matrix.csv").open()))
    assert len(source)==96
    report=[]
    for j in range(0,96,6):
        key,thickness=source[j]["form"],float(source[j]["t"])
        outer,inner,depth=build(key,thickness)
        obj=mesh_obj("fixture",outer,inner,depth,"normal_plane",thickness,key)
        scene.collection.objects.link(obj)
        side=CASES08[key][4]
        name="shell"+str(j//6)
        text=capture(obj,name,kind="study",side=side,source="I01 "+key+" generated quads")
        save(name+".reader.json",text)
        doc=reader.unpack(text)
        proof=doc["proof"]
        assert not proof["unknown"] and proof["closed_edges"] and proof["signed_mm3"]>0
        mesh,_=reader.mesh(text)
        xyz=np.asarray(mesh.vertices)
        tri=xyz[np.asarray(mesh.faces)]
        tree=BVHTree.FromPolygons(mesh.vertices,mesh.faces,all_triangles=True)
        assert all(set(mesh.faces[i]).intersection(mesh.faces[k]) for i,k in tree.overlap(tree))
        # Connected, closed genus-one ring with known ordered caps and two skins.
        assert len(mesh.faces)==2*len(xyz) and np.all(np.linalg.norm(
            np.cross(tri[:,1]-tri[:,0],tri[:,2]-tri[:,0]),axis=1)>0)
        raw=doc["inputs"]["raw"]
        switched=sum(set(p[::2])!=set(raw["triangles"][2*i]).intersection(raw["triangles"][2*i+1])
                     for i,p in enumerate(raw["polygons"]))
        for k,r in enumerate(source[j:j+6]):
            assert r["form"]==key and float(r["t"])==thickness
            fields=[float(r[h]) for h in ("diam","x","y","ax","ay")]+[20,float(-outer[-1,0,2]-20)]
            axis=Axis.from_fields(*fields,side)
            lo,hi,hit=minimum(axis,tri,.005)
            radius=axis.diameter/2
            def phi(points):
                return sdf_gradient((points-axis.top)@axis.frame.T,radius,axis.length)[0]
            signs=phi(xyz)
            edge=None
            if hi<-.02:
                # Strict signs on a single actual edge prove boundary intersection
                # and common material locally. No signed "penetration depth".
                ends=np.asarray(mesh.faces)
                pairs=np.column_stack((ends.ravel(),np.roll(ends,-1,axis=1).ravel()))
                a,b=next((int(a),int(b)) for a,b in pairs if signs[a]<-1e-4 and signs[b]>1e-4)
                edge=[a,b,float(signs[a]),float(signs[b])]
                g=bounds=(0,0)
                relation="penetration"
                proof_kind="opposite strict signs on a shell edge"
            else:
                assert lo>.02
                # With disjoint boundaries, exclude containment of the cylinder
                # by an unobstructed ray from its interior through an open end.
                origin=axis.point(axis.length/2)
                assert tree.ray_cast(origin,(0,0,1))[0] is None
                g=bounds=(float(lo),float(hi))
                relation="separate"
                proof_kind="positive supports and +Z escape from cylinder midpoint"
            status=static.classify(g,relation)
            case=f"I06.row{j+k+1:03}"
            item=dict(id=case,reader=name,mesh_sha=proof["mm_sha"],form=key,t=thickness,
                      axis_fields=fields,side=side,old_phi=[float(r["lower_mm"]),float(r["upper_mm"])],
                      old_material=json.loads(r["material_gap_mm"]),old_status=r["state"],
                      old_outside=r["outside_ends"],new_phi=[float(lo),float(hi)],phi_witness=hit.tolist(),
                      edge=edge,g=g,b=bounds,b_surface=None,modelStatus=status,sourceStatus="unknown",
                      placement="unknown",realStatus="unknown",proof=proof_kind,diagonal_changes=switched,
                      geometry="Blender loop triangles / finite smooth I01 axis; numeric, no static/2 mesh surrogate",
                      difference="float32 + actual diagonal; signed minimum vs material and boundary")
            test(case,r["state"],status,[name,fields,proof["mm_sha"]],proof_kind)
            report.append(item)
        stage(name+" "+str(len(mesh.faces))+" triangles")
    save("comparison.json",report)
    with (out/"comparison.csv").open("x") as stream:
        writer=csv.DictWriter(stream,fieldnames=report[0])
        writer.writeheader()
        for row in report:
            writer.writerow({k:v if isinstance(v,str) else encode(v).strip() for k,v in row.items()})


def reject(name,fn,inputs):
    try:
        fn()
    except ValueError as exc:
        test(name,"reject","reject",inputs,str(exc))
    else:
        raise AssertionError(name)


def read_case(o,key,label,**kw):
    text=capture(o,key,**kw)
    save(label+".reader.json",text)
    return text


def small():
    from tests.v2_09_b.test_b4 import part,cube
    from tests.v2_09_b.test_b4_fix import proof_valid
    from prosthesis_axis import Axis
    bpy.ops.wm.read_factory_settings(use_empty=True)
    s=bpy.context.scene
    u=s.unit_settings
    u.system="METRIC"
    u.scale_length=.001
    k=1000*u.scale_length
    turn=Pose(((0,-1,0),(1,0,0),(0,0,1)),(9,2,-7))
    for sign,side in ((1,"right"),(-1,"left")):
        for slope in (0,1):
            top=[sign*15,-3,-40]
            bottom=[sign*(15-10*slope),-3+5*slope,-290]
            fields=Axis(top,bottom,30).fields(side)
            axis=Axis.from_fields(*fields,side)
            for C in (None,(0,1,0)):
                guide=None if C is None else np.cross(axis.w,C)
                orientation=None
                if guide is not None:
                    y=guide/np.linalg.norm(guide)
                    orientation=Pose(tuple(map(tuple,np.stack([np.cross(y,axis.w),y,axis.w]).T.tolist())),
                                     tuple(axis.top.tolist()))
                label="I03."+side+str(slope)+str(int(C is not None))
                test(label,[15+slope*1.6,-3-.8*slope,*top,*bottom,math.sqrt(62500+125*slope)],
                     [float(fields[1]),float(fields[2]),*axis.top.tolist(),*axis.bottom.tolist(),float(axis.length)],
                     dict(A=top,H=250,delta=[-10*slope,5*slope],fields=list(map(float,fields)),C=C,
                          pose=asdict(orientation) if orientation else None),
                     "depth formula; C is a known direction, no roll from fallback",1e-10)
                test(label+".phase",C is not None,orientation is not None,label,"asymmetric frame")
    wall=part("wall",Tube(33,100,30,"synthetic"),role="shell")
    bar=part("rod",Cylinder(10,80),(18,0,10))
    for i,pose in enumerate((Pose(),turn,Pose.rotation((0,0,1),42),Pose.rotation((0,0,1),80))):
        for x in ((0,18,20) if i<2 else (18,)):
            label=f"I03.J01.{i}.{x}"
            a=replace(wall,pose=pose)
            b=replace(bar,pose=pose.compose(Pose(t=(x,0,10))))
            pair=record(query(label,a,b))
            if i>=2:
                interval=pair["source"]["g"]
                test(label,["unknown",None,True],[pair["source"]["status"],
                     pair["raw"]["g"]["error"]["transform"],interval[0]<2<interval[1]],label,
                     "stored rotation, ideal sign unresolved")
                continue
            w=pair["raw"]["g"]["witness"]
            p,r=[pose.inverse().apply(w[h]) for h in ("a","b")]
            test(label,[[20-x]*2,"contact" if x==20 else "clear",True],
                 [metric(pair),pair["raw"]["modelStatus"],p[:2]==(30,0) and r[:2]==(x+10,0)
                  and 10<=p[2]==r[2]<=90],label,"radii and membership in the optimum segment")
            q=query(label+".mesh",replace(a,n=16),replace(b,n=16))
            p=record(q)
            target=(20-x)*math.cos(math.pi/16)
            test(label+".mesh",[target]*2,metric(p),q.ref,"parallel polygon supports",1e-11)
            test(label+".mesh.type","insufficient" if x==18 else "clear" if not x else "unknown",
                 p["raw"]["modelStatus"],q.ref,"inscribed polygons, unresolved tangent topology")
    m=cube(4,"A")
    a=obj_for("A",m)
    b=obj_for("B",m,(1,1,1))
    ta=read_case(a,"A","A")
    tb=read_case(b,"B","B")
    sa,sb=map(bridge5.stand,(ta,tb))
    cross=query("I03.cross",sa,sb,budget=1)
    p=record(cross,(ta,tb))
    test("I03.J02",["penetration",False,"budget",True],[p["raw"]["modelStatus"],p["search_complete"],
         p["stop"],proof_valid(sa,sb,static.calculate(cross)["pairs"][0]["crossing"])],
         cross.ref,"strict transverse edge in overlapping cubes")
    b.location=(7,0,0)
    far=read_case(b,"B","far")
    op=obj_for("op",replace(m,faces=m.faces[1:]))
    opened=read_case(op,"op","open")
    p=record(query("I04.open",bridge5.stand(opened),bridge5.stand(far)),(opened,far))
    test("I04.J03",[3*k]*2,metric(p,"b_surface"),"I04.open","7 minus two half sides",1e-12)
    assert metric(p) is None and p["raw"]["modelStatus"]=="unknown"
    q=query("I05.base",sa,bridge5.stand(far))
    base=record(q,(ta,far))
    assert metric(base)==[3*k]*2
    test("I05.moveE",[[0,0],[3*k,3*k]],[metric(parse((out/"I03.cross.static.json").read_text())["pairs"][0]),
         metric(base)],["I03.cross","I05.base"],"same A, overlap then 7 minus two half sides")
    for i,pose in enumerate((Pose(),turn)):
        label="I03.unique"+str(i)
        p=record(query(label,replace(part("a",cube(4,"a")),pose=pose),
                 replace(part("b",cube(4,"b")),pose=pose.compose(Pose(t=(6,6,6))))))
        w=p["raw"]["g"]["witness"]
        points=[[u,u,u] if not i else [9-u,2+u,-7+u] for u in (2,4)]
        test(label,points,[w["a"],w["b"]],label,"unique corner pair and exact signed permutation",1e-12)
    for o,t in ((a,(9,2,-7)),(b,(9,9,-7))):
        o.location=t
        o.rotation_euler.z=math.pi/2
    ta2=read_case(a,"A","turnA")
    tb2=read_case(b,"B","turnB")
    p=record(query("I03.float32",bridge5.stand(ta2),bridge5.stand(tb2)),(ta2,tb2))
    test("I03.float32",[3*k]*2,metric(p),"I03.float32","stored quarter turn, two radii",2e-6)
    assert p["raw"]["modelStatus"]=="clear"
    a.rotation_euler.z=b.rotation_euler.z=0
    a.location=(0,0,0)
    b.location=(7,0,0)
    for i,(system,scale) in enumerate((("METRIC",1),("NONE",.001))):
        u.system=system
        u.scale_length=scale
        v=15/(1000 if system=="NONE" else 1)
        if system=="METRIC":
            u.scale_length=.001
        point=obj_for("point"+str(i),replace(m,vertices=tuple((x*v/2,y,z) for x,y,z in m.vertices)))
        point.scale.x=2
        text=read_case(point,"point"+str(i),"point"+str(i))
        test("I04.point"+str(i),[v,30],[point.data.vertices[1].co.x,reader.mesh(text)[0].vertices[1][0]],
             ["point"+str(i),system,v],"X=2*k*local, float32 BU and unit setting",2e-6)
    assert reader.units("METRIC",.001)==1 and reader.units("NONE",.001)==1000
    u.system="METRIC"
    parent=obj_for("parent",m,(5,-3,8))
    parent.scale=(2,1,1)
    parent.rotation_euler.z=math.pi/2
    child=obj_for("child",m,(4,2,1))
    child.parent=parent
    child.scale=(1,3,1)
    nested=obj_for("nested",m,(2,1,0))
    nested.parent=child
    text=read_case(nested,"nested","nested",basis=turn)
    # local (2,2,-2) -> (4,3,-2) -> (8,11,-1) -> (-6,13,7)
    test("I04.parents",np.multiply([11,15,14],k).tolist(),list(reader.mesh(text)[0].vertices[2]),
         "nested","independent child, scaled parent, inverse common basis",4e-6)
    a.scale.x=-1
    mirror=read_case(a,"A","mirror")
    mirrored=reader.mesh(mirror)[0]
    test("I04.mirror",["valid",True,[0,5,1]],[mesh4.validate_mesh(mirrored)[0],
         parse(mirror)["proof"]["signed_mm3"]>0,list(mirrored.faces[0])],"mirror","positive local cube")
    S=np.diag([-1,1,1])
    reflected=Pose((S@turn.R@S).tolist(),(S@turn.t).tolist())
    test("I04.SRS",[-7,5,-3],list(reflected.apply((-3,2,4))),asdict(reflected),"S R S, S t")
    uncertain=read_case(a,"A","mirrorUnknown",kind="unknown")
    reject("I04.unknownMirror",lambda:reader.mesh(uncertain),"mirrorUnknown")
    a.scale.x=0
    reject("I04.zero",lambda:capture(a,"A"),"scale X=0")
    a.scale.x=1
    for name,fn in [("nan",lambda:reader.units("METRIC",float("nan"))),
                    ("inf",lambda:reader.units("NONE",float("inf"))),
                    ("units",lambda:reader.units("IMPERIAL",1)),
                    ("basis",lambda:Pose(((2,0,0),(0,1,0),(0,0,1)))),
                    ("conditioning",lambda:reader.linear(np.diag([1e-12,1,1]))),
                    ("domain",lambda:capture(a,"A",basis=Pose(t=(2e6,0,0))))]:
        reject("I04."+name,fn,name)
    missing=read_case(a,"A","missing",kind="V208")
    reject("I04.missing",lambda:reader.mesh(missing),"missing")
    mod=a.modifiers.new("change","DISPLACE")
    mod.strength=.3
    modified=read_case(a,"A","modifier")
    reject("I04.modifier",lambda:reader.mesh(modified),"modifier")
    assert parse(modified)["proof"]["evaluated_sha"]!=parse(ta)["proof"]["raw_sha"]
    a.modifiers.remove(mod)
    a.color=(1,0,0,1)
    a.select_set(True)
    a.name="renamed"
    camera=bpy.data.objects.new("Camera",bpy.data.cameras.new("Camera"))
    s.collection.objects.link(camera)
    s.camera=camera
    camera.rotation_euler.z=.7
    assert capture(a,"A")==ta
    result=(out/"I05.base.static.json").read_text()
    proof=(out/"I05.base.binding.json").read_text()
    test("I05.camera","current",bridge5.check(result,proof,(ta,far),q),"I05.base","color, selection, name, camera")
    def stale(name,other):
        save(name+".draft.json",asdict(other))
        test("I05."+name,"stale",static.validity(result,other),name,"full static input binding")
    stale("threshold",replace(q,q_clearance=3))
    stale("button",replace(q,q_button=5))
    stale("neighbor",replace(q,second=(sb,)))
    def changed(name,**kw):
        t=read_case(a,"A",name,**kw)
        stale(name,replace(q,first=(bridge5.stand(t),)))
    changed("revision",revision=2)
    changed("state",state="pressed")
    changed("source",source="E second source")
    a.parent=parent
    changed("parent")
    a.parent=None
    a.scale.y=2
    changed("scale")
    a.scale.y=1
    u.scale_length=.01
    moved=read_case(b,"B","unitsB")
    other=read_case(a,"A","unitsA")
    stale("units",replace(q,first=(bridge5.stand(other),),second=(bridge5.stand(moved),)))
    u.scale_length=.001
    a.data.vertices[0].co.x-=.1
    changed("coordinate")
    alt=mesh4.triangulate(("mesh:A",1),Box((4,4,4)),diagonal=1)
    a.data=obj_for("other",alt).data
    changed("diagonal")
    a.data=obj_for("other2",replace(m,faces=m.faces[::-1])).data
    changed("order")
    attr=a.data.attributes.new("shell_region","INT","FACE")
    with_attr=read_case(a,"A","region0")
    attr.data[1].value=1
    after=read_case(a,"A","region1")
    qa=replace(q,first=(bridge5.stand(with_attr),))
    save("region0.static.json",static.dumps(qa))
    test("I05.region","stale",static.validity(static.dumps(qa),replace(qa,first=(bridge5.stand(after),))),
         ["region0","region1"],"same mesh, new FACE label")
    for name,fn in [("duplicate",lambda:reader.unpack('{"inputs":null,'+ta[1:])),
                    ("version",lambda:reader.unpack(ta.replace("reader/1","reader/0"))),
                    ("ref",lambda:reader.unpack(ta.replace("inst:A","inst:B"))),
                    ("sha",lambda:reader.unpack(ta.replace("fixed","other"))),
                    ("proof",lambda:bridge5.check(result,proof.replace("inst:A","inst:C"),(ta,far),q)),
                    ("swap",lambda:bridge5.check(result,proof,(tb,far),q)),
                    ("fabricated",lambda:static.loads(result.replace("clear\"","contact\""))),
                    ("nonfinite",lambda:reader.unpack(ta.replace("-2.0","1e999",1)))]:
        reject("I06."+name,fn,["A","far","I05.base",name])


def scenes(board):
    from tests.v2_09_b.test_b3 import manual,real_pair,functions
    from tests.v2_09_b.test_b4 import select,part
    from scripts.v2_09_b import diagnostics_scene as ds
    from scripts.v2_09_b.gate import validate
    is_e=board=="E"
    project=snapshot.start(manual() if is_e else real_pair())
    document=snapshot.dumps(project)
    assert snapshot.loads(document)==project
    save("assembly.graph.json",document)
    result=project.current.result
    chosen=result.chosen
    info=dict(version=reader.VERSION,board=board,graph=project.current.digest,solution=result.status,
              realStatus="unknown",motion="unknown",q_mm=2,epsilon_mm=.02,checks={})
    if is_e:
        ds.synthetic(chosen)
        _,_,A,B=chosen.windows[0]
        test("I06.windows",[(15,45),((15,45),),(45,145),(45,60),65,("pins","phi_deg")],
             [A.before,A.after,B.before,B.after[0],B.after[1][0],chosen.connections[-1].locks],
             "assembly.graph.json","manual pins + phi, insertion and cut")
        test("I06.windowEnd",145-20/(math.cos(math.radians(8))*math.cos(math.radians(4))),
             B.after[-1][-1],"assembly.graph.json","inclined insertion",1e-10)
        info.update(positions=[asdict(x) for x in chosen.positions],windows=asdict(chosen)["windows"],
                    connections=[asdict(e) for e in chosen.connections],spatial_complete=chosen.spatial_complete)
    else:
        from tests.v2_09_b.fixtures import catalog_fields
        models=validate(project.current.inputs.local)
        fields=project.current.inputs.local.fields
        info["evidence"]={grade:[asdict(f) for f in fields if f.grade==grade] for grade in ("M","R","?")}
        info["separate_catalog_examples"]=[asdict(f) for f in catalog_fields()]
        assert not any(f.grade=="K" for f in fields)
        ds.partial(models)
        save("models.json",[asdict(m) for m in models.values()])
        test("I06.partial",["unknown",None],[result.status,chosen],"assembly.graph.json",
             "no mutually located T01-002 and V01-001")
        info.update(poses=None,length=None,phase=None,depth=None,chosen=None,
                    candidate=["T01-002.free","V01-001.in"],g=None,b=None,b_surface=None,
                    modelStatus="unknown",sourceStatus="unknown",functional="unknown",
                    coverage="partial",inventory="partial",placement="unknown",search_complete=None,
                    stop="missing inputs",A=[15,45],B=None,after=None,permission="unknown",
                    reasons=["display offsets only","no confirmed phase, insertion or tube length",
                             "ear is envelope, screw dimensions and world poses unknown"])
        reject("I06.unresolved",lambda:static.calculate(query("unresolved",select("T01-002","tube"),
               select("V01-001","body"),assembly=static.graph(project))),"assembly.graph.json")
    records={}
    for o in bpy.context.scene.objects:
        if o.type=="MESH":
            text=ds.read(o)
            assert not reader.unpack(text)["proof"]["unknown"]
            records[o["b5_id"]]=text
            save(o["b5_id"]+".reader.json",text)
    info["readers"]={k:parse(t)["sha256"] for k,t in records.items()}
    def check(label,a,b,keys=(),registration=None,**kwargs):
        p=record(query(label,a,b,**kwargs),tuple(records[x] for x in keys),registration=registration)
        d=parse((out/(label+".static.json")).read_text())
        info["checks"][label]=dict(pairs=d["pairs"],functional=d["functional"],digest=d["digest"])
        return p
    if is_e:
        wall=bridge5.stand(records["wall"],"shell")
        core=bridge5.stand(records["core"])
        screw=bridge5.stand(records["screw"])
        air=check("coreGap",wall,core,("wall","core"))
        cross=check("screwWall",wall,screw,("wall","screw"))
        ear=check("earWall",wall,bridge5.stand(records["ear"]),("wall","ear"))
        test("I06.conflict",["penetration",[0,0],True,"clear"],[cross["raw"]["modelStatus"],metric(cross),
             bool(cross.get("crossing")),ear["raw"]["modelStatus"]],["screwWall","earWall"],
             "screw spans x 19.5 to 37.5 through wall, ear ends x20")
        k=parse(records["wall"])["proof"]["k_mm_BU"]
        test("I06.clear",[20*math.cos(math.pi/16)*k]*2,metric(air),"coreGap",
             "concentric E, float32 support",5e-6)
        for i in range(4):
            surf=bridge5.stand(records["wall"],"shell",i)
            p=check("surface"+str(i),surf,core,("wall","core"))
            delta=(23 if i==0 else 20)*math.cos(math.pi/16)
            expected=k*(delta if i<2 else math.hypot(delta,10))
            test("I06.surface"+str(i),[expected]*2,metric(p,"b_surface"),"surface"+str(i),
                 "radial support + axial separation, open patches",5e-6)
            assert p["raw"]["modelStatus"]=="unknown" and metric(p) is None
        frame=bench_frame(project)
        info["registration"]=asdict(frame)
        p=check("resolved",wall,select("open","tube"),("wall",),assembly=static.graph(project),
                registration=frame)
        test("I06.graph",["world","partial","unknown","clear"],[p["coordinate_scope"],p["coverage"],
             p["realStatus"],p["raw"]["modelStatus"]],"resolved","selected envelope within lumen")
        ds.highlights(cross,air,records["wall"])
        info["legend"]="cyan E gap, red model crossing, amber window. Graph envelope is a separate query."
    else:
        # Unchosen pair is never injected into graph/3. Explicit null E diagnostic.
        unknown=static.Stand((("inst:noPose",1),"region","unknown"),"local:body","absent",
            "E missing geometry",None,None,assertion="unknown",coverage="unknown",inventory="unknown")
        p=check("noPose",unknown,part("datum",Box((2,2,2))))
        assert metric(p) is None
        info["legend"]="Blue local envelopes, amber ear or missing data, grey reference shell. No world fit."
    txt=bpy.data.texts.new("B5 GRAPH.json")
    txt.write(document)
    txt.use_fake_user=True
    ds.finish(info)
    save("diagnostics.json",info)
    save("content.json",ds.fingerprint())
    save("preview.svg",ds.diagram())
    path=out/("diagnostic_"+board+".blend")
    assert not path.exists()
    assert bpy.ops.wm.save_as_mainfile(filepath=str(path),compress=True)=={"FINISHED"}


def verify(source):
    from scripts.v2_09_b import diagnostics_scene as ds
    board=bpy.context.scene["board"]
    folder=Path(source)
    assert "nakladka_v2" not in bpy.context.preferences.addons
    old=(folder/"content.json").read_text()
    new=ds.fingerprint()
    save("content.json",new)
    save("preview.svg",ds.diagram())
    test("I06.reopen."+board,digest(parse(old)),digest(parse(new)),board,
         "saved scene matrices, visibility, collections, meshes, text and values")
    assert old==new and ds.diagram()==(folder/"preview.svg").read_text()
    for o in bpy.context.scene.objects:
        if o.type=="MESH":
            assert ds.read(o)==(folder/(o["b5_id"]+".reader.json")).read_text()
    assert bpy.data.texts["B5 GRAPH.json"].as_string().strip()==(folder/"assembly.graph.json").read_text().strip()
    assert parse(bpy.data.texts["B5 RESULTS.json"].as_string())==parse((folder/"diagnostics.json").read_text())
    for file in sorted(folder.glob("*.static.json")):
        result=file.read_text()
        proof=file.with_name(file.name.replace(".static.",".binding.")).read_text()
        sources=[(folder/(link["key"][0][0][5:]+".reader.json")).read_text() for link in parse(proof)["links"]]
        current=static.loads(result)
        frame=None
        if file.name=="resolved.static.json":
            from tests.v2_09_b.test_b3 import manual
            project=snapshot.start(manual())
            frame=bench_frame(project)
            assert bridge5.registration_loads((folder/"resolved.frame.json").read_text())==frame
            assert parse(bpy.context.scene["diagnostics"])["registration"]==parse(encode(asdict(frame)))
            current=replace(current,assembly=static.graph(project))
        assert bridge5.check(result,proof,sources,current,frame)=="current"
    assert ds.fingerprint()==new


def functional():
    from tests.v2_09_b.test_b4 import part,select,functions
    from scripts.v2_09_b import diagnostics_scene as ds
    ds.begin("function")
    stop=part("stop",Box((2,4,4)),(48,0,15))
    states={}
    for press in (0,5):
        edge=42-press
        o=ds.body("L01","button",Box((edge,2,2)),(edge/2,0,15),ds.BLUE,"E L01 state "+str(press))
        o["state"]="q"+str(press)
        bpy.context.view_layer.update()
        t=ds.read(o)
        save("button"+str(press)+".reader.json",t)
        states[press]=bridge5.stand(t)
        access=part("access",Box((14,8,8)),(edge+7,0,15),role="access")
        q=query("button"+str(press),(states[press],access),stop,q_button=press)
        frame=functional_frame(stop,press,access)
        p=record(q,(t,),registration=frame)
        test("I06.button"+str(press),[47-edge]*2,metric(p),q.ref,"E stop x47, recorded state",3e-6)
        test("I06.function"+str(press),["blocked","unknown","unknown"],[bridge5.button(q,states,(t,),frame),
             bridge5.button(replace(q,q_button=5-press),states,(t,),frame),bridge5.button(q,{},(t,),frame)],q.ref,
             "matching state and overlapping access box only")
        bpy.data.objects.remove(o,do_unlink=True)
    for name,role,t,want in (("P01","channel",(0,0,12),"blocked"),("L01","access",(30,0,12),"unknown")):
        p=record(query(name,part(name,Box((6,6,20)),t,role=role),part("cap",Box((2,2,2)),(0,0,14))))
        test("I06."+name,want,p["functional"],name,"intersection or incomplete inventory")
    project=snapshot.start(functions(None))
    g=static.graph(project)
    p=record(query("missingGuide",select("P01-001","thread"),stop,assembly=g),
             registration=functional_frame(stop,project=project))
    test("I06.guide",None,metric(p),"missingGuide","guide missing")
    p=record(query("R01",select("R01-001","section.1","foot"),select("R01-001","section.3","socket"),assembly=g))
    test("I06.R01",["relative",[5,5],"unknown"],[p["coordinate_scope"],metric(p),p["realStatus"]],
         "R01","two separate static groups, z20 to z25")


def patches(source):
    """I01 also has a 96-gon sampling proxy. Test explicit OPEN subsets only."""
    from build_prosthesis_study import tube_mesh, Axis
    from mathutils.bvhtree import BVHTree
    from tests.v2_09_b.test_b4 import part
    folder=Path(source)
    table=parse((folder/"comparison.json").read_text())
    assert len(table)==96
    def patch(name,verts,face,origin):
        triangle=mesh4.Mesh(("mesh:"+name,1),tuple(tuple(verts[int(i)]) for i in face),((0,1,2),))
        return replace(part(name,triangle),coverage="partial",source=origin)
    last=None
    for row in table:
        if last!=row["reader"]:
            last=row["reader"]
            text=(folder/(last+".reader.json")).read_text()
            mesh,ids=reader.mesh(text)
            doc=parse(text)
            assert doc["proof"]["mm_sha"]==row["mesh_sha"]
            tree=BVHTree.FromPolygons(mesh.vertices,mesh.faces,all_triangles=True)
        axis=Axis.from_fields(*row["axis_fields"],row["side"])
        v,f=tube_mesh(axis,96)
        vs,fs=v.tolist(),f.tolist()
        rod=BVHTree.FromPolygons(vs,fs,all_triangles=True)
        hits=sorted(tree.overlap(rod))
        if hits:
            i,j=hits[0]
        else:
            pt=row["phi_witness"]
            i=tree.find_nearest(pt)[2]
            j=rod.find_nearest(pt)[2]
        name=row["id"]+".patch"
        a=patch("wallPatch",mesh.vertices,mesh.faces[i],doc["sha256"]+" face "+str(i))
        b=patch("probePatch",vs,fs[j],digest((vs,fs))+" face "+str(j))
        p=record(query(name,a,b))
        distance=metric(p,"b_surface")
        assert p["search_complete"] and metric(p) is None and p["raw"]["modelStatus"]=="unknown"
        assert max(row["old_phi"][0],row["new_phi"][0])<=min(row["old_phi"][1],row["new_phi"][1])
        assert max(row["old_material"][0],row["g"][0])<=min(row["old_material"][1],row["g"][1])
        test(name,row["old_status"]=="penetration",distance==[0,0],name,
             "I01 independent 96-gon BVH overlap vs exact supplied face pair")
        if not hits:
            assert distance[0]>=row["g"][0]
        row.update(patch_static=name,wall_face=i,wall_polygon=doc["inputs"]["raw"]["polygon_index"][i],
                   wall_indices=mesh.faces[i],probe_face=j,probe_indices=fs[j],probe_sha=digest((vs,fs)),
                   probe_sagitta_mm=axis.diameter/2*(1-math.cos(math.pi/96)),
                   patch_b_surface=distance,patch_status="unknown",patch_coverage="two triangles only",
                   phi_overlap=True,material_overlap=True)
    save("paired.json",table)
    with (out/"paired.csv").open("x") as stream:
        writer=csv.DictWriter(stream,fieldnames=table[0])
        writer.writeheader()
        for row in table:
            writer.writerow({k:v if isinstance(v,str) else encode(v).strip() for k,v in row.items()})


if __name__=="__main__":
    main()
