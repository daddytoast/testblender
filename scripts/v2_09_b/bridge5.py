"""Binding to graph/3 and static/2. No Blender names in the numeric keys."""
from dataclasses import asdict, dataclass
from . import clearance4 as static, shell_reader as reader, snapshot
from .codec import parse, _decode
from .frames import Pose, require
from .records import Ref, check_ref, word


@dataclass(frozen=True)
class Registration:
    """Independent declaration by the E fixture, never inferred from a query or proof.

    All coordinates must already be in this one right-handed world in mm.
    Reader members bind owner, kind and provenance. Independent stands bind
    the complete declared placement, including the shape, pose and state.
    """
    ref: Ref
    source: str
    scene: Ref | None
    system: str | None
    scale: float | None
    members: tuple[tuple[Ref,str,str],...]
    graph: tuple[Ref,str] | None
    anchor: Ref | None
    stands: tuple[tuple[static.Key,str],...]
    basis_BU: Pose = Pose()
    world_from_graph_mm: Pose = Pose()
    scope: str = "world"
    unit: str = "mm"
    version: str = "frame/1"


def registration_loads(text):
    registration = _decode(Registration,parse(text))
    require(snapshot.encode(asdict(registration))==text,"frame schema")
    return registration


def validate_registration(frame, query, inputs, selected, independent):
    require(type(frame) is Registration,"missing external registration")
    snapshot.immutable(frame)
    registration_loads(snapshot.encode(asdict(frame)))
    check_ref(frame.ref,"frame")
    require(frame.version=="frame/1" and frame.scope=="world" and frame.unit=="mm"
            and word(frame.source),"unsupported frame or missing evidence")
    require(frame.basis_BU==Pose() and frame.world_from_graph_mm==Pose(),
            "only explicitly co-registered origins and axes are supported")
    if inputs:
        require(frame.scene is not None,"missing scene")
        check_ref(frame.scene,"scene")
        board = "scene:E" if selected else "scene:function"
        require(frame.scene==(board,1) and
                frame.ref==("frame:"+frame.scene[0][6:],1),"unregistered board")
        reader.units(frame.system,frame.scale)
        expected = {}
        for owner,kind,source in frame.members:
            check_ref(owner,"inst")
            require(owner not in expected and kind in ("positive","shell")
                    and word(source),"duplicate or unsupported reader member")
            expected[owner] = kind,source
        require(expected.keys()==inputs.keys(),"unregistered reader members")
        for owner,d in inputs.items():
            require((d["kind"],d["source"])==expected[owner],"reader provenance")
            require(tuple(d["scene"])==frame.scene and d["system"]==frame.system
                    and d["scale"]==frame.scale and _decode(Pose,d["basis_BU"])==frame.basis_BU,
                    "reader outside registered frame")
    else:
        require(frame.ref==("frame:guide",1) and not frame.members and
                frame.scene is frame.system is frame.scale is None,"unexpected reader frame")

    expected = dict(frame.stands)
    require(len(expected)==len(frame.stands)==len(independent)
            and expected=={i.key:snapshot.digest(asdict(i)) for i in independent},
            "independent stand placement")
    if not selected:
        require(frame.graph is frame.anchor is query.assembly is None,"unexpected graph")
        return
    graph = query.assembly
    require(graph is not None and frame.graph==(graph.ref,graph.digest),"graph identity")
    project = static.read_graph(graph)
    anchors = project.current.inputs.anchors
    require(len(anchors)==1 and anchors[0].owner==frame.anchor and anchors[0].fixed
            and anchors[0].pose==Pose() and anchors[0].grade=="E"
            and anchors[0].source==("src:bench",1),"missing E world anchor")
    for item in selected:
        _,position,_ = static.resolve(item,project)
        # A graph-only pair can stay relative. In a mixed query never compare
        # relative regions as world. Missing guide + E stop stays unresolved.
        if position.world is None:
            require(not inputs and len(selected)==1 and position.relative is None,
                    "no registered world pose")


def check_display(d):
    require(d["scene"][0]!="scene:partial" and "display offset" not in d["source"],
            "display coordinates are not material poses")


def stand(text, role="material", region=None):
    mesh, _ = reader.mesh(text,region)
    doc = parse(text)
    d = doc["inputs"]
    check_display(d)
    name = "whole" if region is None else "surface."+str(region)
    return static.Stand((tuple(d["owner"]),"region",name),"local:body",d["state"],
                        "E digital "+doc["sha256"],mesh,Pose(),role,
                        coverage="complete" if region is None else "partial")


def bind(query, records, registration=None):
    """Match every direct digital stand, including partial original face maps."""
    owners,inputs = {},{}
    basis = None
    for text in records:
        doc = reader.unpack(text)
        d = doc["inputs"]
        check_display(d)
        frame = (d["scene"],d["basis_BU"],d["system"],d["scale"])
        require(basis is None or basis==frame, "frame mismatch")
        basis = frame
        key = tuple(d["owner"])
        require(key not in owners,"duplicate Ref")
        owners[key] = text
        inputs[key] = d
    links = []
    used = set()
    selected,independent = [],[]
    for item in query.first+query.second:
        if isinstance(item,static.Select):
            selected.append(item)
            continue
        key,_,name = item.key
        if key in owners or item.source.startswith("E digital "):
            require(key in owners, "missing source")
            region = None if name=="whole" else int(name.split(".")[-1])
            text = owners[key]
            require(item==stand(text,item.role,region),"stand mismatch")
            used.add(key)
            links.append(dict(key=item.key,mesh=item.shape.ref,reader=parse(text)["sha256"],
                              triangle_ids="identity" if region is None else reader.mesh(text,region)[1]))
        else:
            independent.append(item)
    require(set(owners)==used,"dangling snapshot")
    if sum(map(bool,(inputs,selected,independent)))>1:
        validate_registration(registration,query,inputs,selected,independent)
    else:
        require(registration is None,"unexpected registration")
    return links


def export(query, records, registration=None):
    links = bind(query, records, registration)
    result = static.dumps(query)
    content = dict(version="2.09-B.5/1",links=links,static_sha=snapshot.digest(parse(result)))
    if registration is not None:
        content.update(version="2.09-B.5/2",registration=asdict(registration),
                       frame_sha=snapshot.digest(asdict(registration)))
    return result,snapshot.encode(dict(**content,sha256=snapshot.digest(content)))


def check(result, proof, records, current, registration=None, *,
          current_records=None, current_registration=None):
    """Caller supplies trusted old and live inputs independently of the proof.
    Omitted live arguments mean the caller is reusing the same inputs.
    """
    live = registration if current_registration is None else current_registration
    bind(current,records if current_records is None else current_records,live)
    q = static.loads(result)
    require(export(q,records,registration)==(result,proof),"bridge signature")
    if live!=registration or (live is not None and
                              snapshot.encode(asdict(live))!=snapshot.encode(asdict(registration))):
        return "stale"
    return static.validity(result,current)


def button(query, measured, records=(), registration=None):
    """Only these two explicitly supplied E states have matching geometry."""
    items = [s for s in query.first if isinstance(s,static.Stand) and s.key[0][0]=="inst:button"]
    if query.q_button not in (0,5) or len(items)!=1 or measured.get(query.q_button)!=items[0]:
        return "unknown"
    bind(query,records,registration)
    return static.calculate(query)["functional"]

