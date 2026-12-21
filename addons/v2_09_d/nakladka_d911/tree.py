"""One tagged, private Blender collection tree per applied assembly."""
import bpy
from uuid import uuid4

KEY="nakladka_d911_tree"
ROW="nakladka_d911_row"


def inspect(scene,state):
    if not state:
        return None,{}
    token=state["tree"]
    roots=[c for c in scene.collection.children if c.get(KEY)==token]
    if len(roots)!=1 or roots[0].users!=1 or roots[0].objects:
        raise ValueError("Проверьте коллекцию голени")
    root=roots[0]
    groups={c.get(ROW):c for c in root.children}
    if (len(groups)!=len(root.children) or set(groups)!={r[0] for r in state["rows"]}
            or any(c.get(KEY)!=token or c.children or c.users!=1 for c in root.children)):
        raise ValueError("Повреждены коллекции деталей")
    return root,groups


def cleanup(root):
    if root is None:
        return
    for group in list(root.children):
        if group.get(KEY)==root.get(KEY) and not group.objects and not group.children:
            bpy.data.collections.remove(group)
    if not root.children and not root.objects:
        bpy.data.collections.remove(root)


def stage(scene,rows,titles,sides,objects,old_groups):
    root=bpy.data.collections.new("Голень")
    root[KEY]=uuid4().hex
    try:
        scene.collection.children.link(root)
        for i,(uid,_,_,_) in enumerate(rows,1):
            title=titles[uid]
            group=bpy.data.collections.new(f"{i:02} · {title}")
            group[KEY],group[ROW]=root[KEY],uid
            root.children.link(group)
            if uid in old_groups:
                group.hide_viewport=old_groups[uid].hide_viewport
            body=objects[uid]
            group.objects.link(body)
            for n,s in enumerate((v for v in sides if v["owner"]==uid),1):
                obj=objects[s["uid"]]
                group.objects.link(obj)
    except Exception:
        detach(root)
        raise
    return root


def detach(root):
    if root:
        for group in root.children:
            for obj in list(group.objects):
                group.objects.unlink(obj)
        cleanup(root)
