"""Two static inspection boards. All bindings are explicit, no registered callbacks."""
import math
from pathlib import Path
from xml.sax.saxutils import escape
import bpy
import numpy as np
from mathutils import Quaternion
from . import mesh4, shell_reader as reader
from .snapshot import digest, encode
from .codec import parse
from .shapes import Box, Cylinder, Tube

INK=(.87,.93,1,1)
CYAN=(.05,.68,.86,1)
BLUE=(.13,.34,.61,1)
AMBER=(1,.56,.11,1)
RED=(1,.055,.04,1)
GRAY=(.32,.42,.54,1)


def begin(label):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    s=bpy.context.scene
    s.name="B.5   /   "+label
    s.unit_settings.system="METRIC"
    s.unit_settings.scale_length=.001
    s.unit_settings.length_unit="MILLIMETERS"
    s["version"]=reader.VERSION
    s["board"]=label
    return s


def group(name):
    col=bpy.data.collections.get(name)
    if not col:
        col=bpy.data.collections.new(name)
        bpy.context.scene.collection.children.link(col)
    return col


def place(collection,key,data,t,color):
    o=bpy.data.objects.new(key,data)
    group(collection).objects.link(o)
    o["b5_id"]=key
    o["revision"]=1
    o.color=color
    o.location=t
    return o


def body(collection,key,shape,t,color,source,kind="positive",n=16):
    mesh=mesh4.triangulate(("mesh:"+key,1),shape,n)
    data=bpy.data.meshes.new(key+" local")
    data.from_pydata(mesh.vertices,[],mesh.faces)
    data.update()
    if kind=="shell":
        attr=data.attributes.new("shell_region","INT","FACE")
        attr.data.foreach_set("value",np.repeat([0,1,3,2],2*n).astype("i"))
    o=place(collection,key,data,t,color)
    o["source"]=source
    o["kind"]=kind
    return o


def label(text,x,z,size,color=INK,layer="00   /   Legend"):
    font=bpy.data.curves.new("Legend","FONT")
    font.body=text
    font.size=size
    font.align_y="CENTER"
    o=place(layer,"note."+str(len(bpy.data.objects)),font,(x,-100,z),color)
    o.rotation_euler.x=math.pi/2
    o.show_in_front=True
    return o


def line(key,points,color,width=.35,layer="04   /   Coordinates"):
    curve=bpy.data.curves.new(key,"CURVE")
    curve.dimensions="3D"
    curve.bevel_depth=width
    spline=curve.splines.new("POLY")
    spline.points.add(len(points)-1)
    for p,v in zip(spline.points,points):
        p.co=(*v,1)
    obj=place(layer,key,curve,(0,0,0),color)
    obj.show_in_front=True
    return obj


def port(key,t,R):
    for i,c in enumerate((AMBER,CYAN,INK)):
        v=np.asarray(t)+np.asarray(R)[:,i]*8
        line(key+"."+str(i),[t,v],c)
    obj=place("04   /   Coordinates",key,None,t,INK)
    obj.rotation_mode="QUATERNION"
    from mathutils import Matrix
    obj.rotation_quaternion=Matrix(R).to_quaternion()
    obj.empty_display_type="ARROWS"
    obj.empty_display_size=7


def read(o):
    return reader.read(o,o["b5_id"],scene=("scene:"+bpy.context.scene["board"],1),
                       revision=o["revision"],source=o["source"],kind=o["kind"],
                       side=o.get("side"),state=o.get("state","fixed"))


def synthetic(chosen):
    begin("E")
    wall=body("01   /   Shell","wall",Tube(33,100,30,"synthetic"),(0,0,45),BLUE,
              "E hollow 16-gon, original four FACE regions","shell")
    wall.display_type="WIRE"
    body("02   /   E parts","core",Cylinder(10,80),(0,0,55),CYAN,"E solid rod")
    body("02   /   E parts","ear",Box((10,12,12)),(15,0,88),BLUE,"E separate ear")
    body("03   /   Conflict","screw",Box((18,4,5)),(28.5,.75,88),RED,"E separate test screw")
    line("axis",[(0,0,0),(0,0,155)],INK,.2)
    for z in (45,145):
        line("rim"+str(z),[(33*math.cos(i*math.pi/8),33*math.sin(i*math.pi/8),z)
                           for i in range(17)],BLUE,.55)
    for sign in (-1,1):
        line("wallSide"+str(sign),[(33*sign,0,z) for z in (45,145)],BLUE,.55)
    for name,z in (("head",0),("free",145)):
        port(name,(0,0,z),np.diag([1,-1,-1]) if not z else np.eye(3))
    for pos in chosen.positions:
        if pos.owner[0]=="inst:v":
            port("v.in",pos.world.t,np.array(pos.world.R)@np.diag([1,-1,-1]))
    for window in chosen.windows[0][2:]:
        key,ranges=window.name,window.after
        for i,(lo,hi) in enumerate(ranges):
            line(key+str(i),[(-43,0,lo),(-43,0,hi)],AMBER if key=="A" else CYAN,1)
        label(key,-51,ranges[0][0]+8,5)
    label("01    /    DIGITAL BENCH     +Z", -52,171,8)
    label("E     /     STATIC  2.09-B.5",56,145,7,CYAN)
    label("16 sides    |    q 2 mm    eps 0.02",56,132,5)
    label("Core   /   wall",56,113,6,CYAN)
    label("Screw   /   wall",56,88,6,RED)
    label("Local channels   /   A + B",56,62,5,AMBER)
    label("A    15 - 45    >    15 - 45",56,52,4.5)
    label("B    45 - 145    >    45 - 60   +   65 - 124.75",56,42,4.5)
    label("head > out    /    free > in    /    locked phi 35",56,29,4.5)
    label("E only    /    real + motion unknown",56,12,5,AMBER)
    label("0", -12,0,4)
    label("145", -18,151,4)
    line("metric10",[(56,0,0),(66,0,0)],INK,.5)
    label("10 mm",70,0,4)
    bpy.context.view_layer.update()


def highlights(pair,clear,wall_text):
    w=clear["raw"]["g"]["witness"]
    line("minimum",[w["a"],w["b"]],CYAN,.65,"03   /   Conflict")
    cross=pair["crossing"]
    i=cross["featureA"]["face"]
    mesh,ids=reader.mesh(wall_text)
    points=[mesh.vertices[j] for j in mesh.faces[i]]
    line("wall.face."+str(ids[i]),points+[points[0]],RED,.65,"03   /   Conflict")
    line("leader",[cross["point"],(51,0,88)],RED,.32,"03   /   Conflict")
    label("g = b = %.4f mm    /    clear"%clear["raw"]["g"]["bounds"][0],56,103,4.5)
    label("g = b = 0    /    penetration    /    face "+str(i),56,78,4.5,RED)


def partial(models):
    s=begin("partial")
    with bpy.data.libraries.load(str(Path.cwd()/"builds/V2_09_prosthesis_study.blend"),link=False) as (_,dst):
        dst.objects=["Оболочка · C · 3 мм"]
    shell=dst.objects[0]
    assert shell.library is None and shell.data.library is None
    for lib in list(bpy.data.libraries):
        assert not lib.users_id
        bpy.data.libraries.remove(lib)
    group("01   /   V2.09 context only").objects.link(shell)
    shell["source"]="V2.09 reference C, unpaired"
    shell["kind"]="study"
    shell["b5_id"]="context"
    shell["revision"]=1
    shell["side"]="right"
    shell.color=GRAY
    shell.display_type="SOLID"
    for ref,model in models.items():
        name=ref[0][5:]
        x=175 if name=="T01-002" else 305
        shift=np.array([x,0,-184])
        layer="02   /   "+name+"   local"
        label(name,x-28,-100,10,CYAN)
        label("local 0",x-18,-201,7)
        for r in model.regions:
            if r.role!="envelope" or r.shape is None or r.pose is None:
                continue
            assert np.array_equal(r.pose.R,np.eye(3))
            o=body(layer,name+"."+r.id,r.shape,shift+r.pose.t,AMBER if r.id=="ear" else BLUE,
                   "B.2 local envelope "+name+"."+r.id+" / display offset only",n=32)
            o["display_only"]=True
            o["owner"]=encode(ref)
            o["local_mm"]=encode(r.pose.t)
        for p in model.ports:
            if p.face:
                port(name+"."+p.id,shift+p.face.t,p.face.R)
    label("02    /    LOCAL ENVELOPES",104,-8,17)
    label("M + R    /    NO WORLD POSES",104,-40,12,AMBER)
    label("K values stay separate   /   no fit inferred",104,-63,9)
    label("V2.09    /    context",-68,24,12)
    label("?",168,-116,20,AMBER,"03   /   Missing dimensions")
    label("tube length ?",125,-229,9,AMBER)
    label("ear   /   screws ?",267,-229,9,AMBER)
    label("depth  -    phase  -    connection  -",103,-265,11)
    label("g   /   b   /   access    UNKNOWN",103,-297,13,AMBER)
    label("No assembly    /    measured fragments only",103,-321,9)
    line("metric50",[(105,0,-350),(155,0,-350)],INK,1)
    label("50 mm",166,-350,8)
    bpy.context.view_layer.update()


def finish(info):
    s=bpy.context.scene
    s["diagnostics"]=encode(info)
    txt=bpy.data.texts.new("B5 RESULTS.json")
    txt.write(json_pretty(info))
    txt.use_fake_user=True
    for area in bpy.context.screen.areas:
        if area.type=="VIEW_3D":
            space=area.spaces.active
            space.overlay.show_overlays=False
            space.shading.type="SOLID"
            space.shading.color_type="OBJECT"
            space.shading.light="STUDIO"
            space.shading.background_type="VIEWPORT"
            space.shading.background_color=(.019,.032,.055)
            view=space.region_3d
            view.view_rotation=Quaternion((1,0,0),math.pi/2)
            view.view_perspective="ORTHO"
            view.view_location=(50,0,82) if s["board"]=="E" else (160,0,-165)
            view.view_distance=215 if s["board"]=="E" else 470
    bpy.context.view_layer.update()


def json_pretty(info):
    import json
    return json.dumps(info,ensure_ascii=False,allow_nan=False,sort_keys=True,indent=2)


def fingerprint():
    s=bpy.context.scene
    assert not bpy.data.libraries and not any(t.use_module for t in bpy.data.texts)
    items={}
    for o in s.objects:
        item=dict(matrix=[list(row) for row in o.matrix_world],type=o.type,color=list(o.color),
                  display=o.display_type,visible=o.visible_get(),front=o.show_in_front,
                  collections=sorted(c.name for c in o.users_collection),properties=dict(o.items()))
        if o.type=="FONT":
            item.update(label=o.data.body,size=o.data.size)
        if o.type=="MESH":
            item.update(reader=parse(read(o))["sha256"])
        if o.type=="CURVE":
            item.update(points=[list(p.co) for p in o.data.splines[0].points],width=o.data.bevel_depth)
        items[o.name]=item
    return encode(dict(objects=items,collections={c.name:c.hide_viewport for c in bpy.data.collections},
                       board=s["board"],version=s["version"],diagnostics=parse(s["diagnostics"]),
                       texts={t.name:digest(t.as_string()) for t in bpy.data.texts}))


def diagram():
    """Front orthographic projection of actual objects. Uniform BU axis scale."""
    s=bpy.context.scene
    box="-65 -185 275 205" if s["board"]=="E" else "-85 -44 520 420"
    svg=[f'<svg xmlns="http://www.w3.org/2000/svg" width="1000" viewBox="{box}">',
         '<rect x="-100" y="-200" width="800" height="700" fill="#0d192b"/>']
    def colour(o):
        return "#"+"".join("%02x"%round(255*c**.5) for c in o.color[:3])
    def path(v,c,w,fill="none"):
        pts=" ".join("%.5f,%.5f"%(x,-z) for x,y,z in v)
        svg.append(f'<polyline points="{pts}" stroke="{c}" fill="{fill}" stroke-width="{w}"/>')
    for o in sorted(s.objects,key=lambda o:(["MESH","CURVE","EMPTY","FONT"].index(o.type),o.name)):
        c=colour(o)
        if o.type=="MESH":
            vs=np.asarray([tuple(o.matrix_world@v.co) for v in o.data.vertices])
            if o.get("kind")=="study":
                rings=vs[:len(vs)//2].reshape(-1,96,3)
                points=[r[r[:,0].argmin()] for r in rings]+[r[r[:,0].argmax()] for r in rings[::-1]]
                path(points,c,.5,"#293e59")
            else:
                for p in o.data.polygons:
                    v=vs[list(p.vertices)]
                    path([*v,v[0]],c,.11,c if o.display_type!="WIRE" else "none")
        if o.type=="CURVE":
            pts=[tuple(p.co)[:3] for p in o.data.splines[0].points]
            if o.name.startswith("metric"):
                assert math.dist(*pts)==int(o.name[6:])
            path(pts,c,2*o.data.bevel_depth)
        if o.type=="FONT":
            svg.append(f'<text fill="{c}" x="{o.location.x}" y="{-o.location.z}" '
                       f'font-size="{.77*o.data.size}" font-family="sans-serif">{escape(o.data.body)}</text>')
    return "\n".join(svg+["</svg>"])
