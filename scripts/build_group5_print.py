# -*- coding: utf-8 -*-
"""
ГРУППА 5 — «NK.5_Печать» (Split for printer bed / print orientation)
========================================================================
Последняя группа: режет переднюю/заднюю половину (уже с закладными из
Группы 4) на печатаемые сегменты, если высота накладки превышает
рабочую зону принтера, и делает стык менее заметным наклоном плоскости
разреза.

Состоит из 2 вложенных groups:

  NK.5b_Крышка_среза - переиспользуемый "капсюль": берёт меш С ОТКРЫТЫМИ
      рёбрами после булевого разреза (Edge Neighbors != 2) и закрывает
      их плоской "крышкой" через Mesh to Curve -> Fill Curve (режим
      NGONS корректно обрабатывает КОЛЬЦЕВОЕ сечение - и внешний, и
      внутренний контур одновременно, оставляя дырку внутри кольца,
      а не заливая её). Проверено отдельным тестом на полой трубе
      перед сборкой: 0 открытых рёбер, положительный объём.

  NK.5a_Разрез_с_крышкой - режет геометрию ОДНОЙ плоскостью (точка +
      нормаль, необязательно горизонтальная - см. "Наклон_шва_град")
      на 2 части через Boolean INTERSECT с гигантским кубом-
      полупространством (тот же приём, что и разрез перед/зад в
      Группе 3/4), и закрывает обе получившиеся части через NK.5b.

  NK.5_Печать - верхний уровень: считает, сколько сегментов нужно
      (по высоте A->B и рабочей зоне принтера), режет Перед и Зад
      (максимум на 2 сегмента в этой версии - см. "Известные
      упрощения" в документации).

Печать по умолчанию рассчитана на Elegoo Centauri Carbon (рабочая
зона ~256x256x256 мм - см. docs/05_group5_print.md, уточните под
свой принтер).

Запуск:
    blender --background --python scripts/build_group5_print.py
"""

import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from dataclasses import dataclass
import bpy
from mathutils.bvhtree import BVHTree
from mathutils.kdtree import KDTree
from nodes_common import (
    new_group, add_input, add_output, add_node, make_frame, link,
    out_sock, in_sock,
)
from build_group3_shell import _grp

CAP_NAME = "NK.5b_Крышка_среза"
CUT_NAME = "NK.5a_Разрез_с_крышкой"
PRINT_NAME = "NK.5_Печать"


# ----------------------------------------------------------------------
# 1) NK.5b_Крышка_среза
# ----------------------------------------------------------------------
def build_cap():
    tree = new_group(CAP_NAME)
    add_input(tree, "Mesh", "NodeSocketGeometry",
              description="Меш с открытыми (граничными) рёбрами после Boolean-разреза.")
    add_output(tree, "Mesh", "NodeSocketGeometry", "Тот же меш с закрытыми крышкой рёбрами.")

    gin = tree.nodes.new("NodeGroupInput")
    gin.name = "5b.01 Вход"; gin.label = "5b.01 Входные параметры"; gin.location = (-300, 0)
    gout = tree.nodes.new("NodeGroupOutput")
    gout.name = "5b.99 Выход"; gout.label = "5b.99 Выход"; gout.location = (1600, 0)

    n02 = add_node(tree, "GeometryNodeInputMeshEdgeNeighbors", "5b.02",
                    "Кол-во граней на каждом ребре", 0, -150)

    n03 = add_node(tree, "FunctionNodeCompare", "5b.03",
                    "ребро открытое? (соседей != 2)", 260, -150,
                    data_type='INT', operation='NOT_EQUAL')
    link(tree, n02, "Face Count", n03, "A_INT")
    in_sock(n03, "B_INT").default_value = 2

    n04 = add_node(tree, "GeometryNodeMeshToCurve", "5b.04",
                    "Открытые рёбра -> контур(ы)-кривая(ые)", 520, 100)
    tree.links.new(gin.outputs["Mesh"], in_sock(n04, "Mesh"))
    link(tree, n03, "Result", n04, "Selection")

    n05 = add_node(tree, "GeometryNodeFillCurve", "5b.05",
                    "Залить контур(ы) плоской крышкой (кольцо остаётся "
                    "с дыркой - учтён и внешний, и внутренний контур)",
                    780, 100, mode='NGONS')
    link(tree, n04, "Curve", n05, "Curve")

    n06 = add_node(tree, "GeometryNodeJoinGeometry", "5b.06",
                    "Исходный меш + крышка", 1040, 0)
    tree.links.new(gin.outputs["Mesh"], n06.inputs["Geometry"])
    tree.links.new(n05.outputs["Mesh"], n06.inputs["Geometry"])

    n07 = add_node(tree, "GeometryNodeMergeByDistance", "5b.07",
                    "Сварить крышку с краем меша (0.01мм)", 1300, 0)
    link(tree, n06, "Geometry", n07, "Geometry")
    in_sock(n07, "Distance").default_value = 0.01

    tree.links.new(n07.outputs["Geometry"], gout.inputs["Mesh"])

    frame1 = make_frame(tree, "КРЫШКА СРЕЗА (Edge Neighbors -> Mesh to Curve -> Fill Curve -> Join -> Merge)",
                         [n02, n03, n04, n05, n06, n07])
    return tree


# ----------------------------------------------------------------------
# 2) NK.5a_Разрез_с_крышкой
# ----------------------------------------------------------------------
def build_cut(cap_tree):
    tree = new_group(CUT_NAME)
    add_input(tree, "Geometry", "NodeSocketGeometry")
    add_input(tree, "Точка_на_плоскости", "NodeSocketVector")
    add_input(tree, "Нормаль_плоскости", "NodeSocketVector", default=(0.0, 0.0, 1.0))
    add_output(tree, "Часть_A", "NodeSocketGeometry", "Сторона, куда указывает нормаль.")
    add_output(tree, "Часть_B", "NodeSocketGeometry", "Противоположная сторона.")

    gin = tree.nodes.new("NodeGroupInput")
    gin.name = "5a.01 Вход"; gin.label = "5a.01 Входные параметры"; gin.location = (-400, 0)
    gout = tree.nodes.new("NodeGroupOutput")
    gout.name = "5a.99 Выход"; gout.label = "5a.99 Выход"; gout.location = (2200, 0)

    def GI(name):
        return gin.outputs[name]

    n02 = add_node(tree, "ShaderNodeVectorMath", "5a.02",
                    "единичная нормаль плоскости", 0, -100, operation='NORMALIZE')
    tree.links.new(GI("Нормаль_плоскости"), in_sock(n02, "Vector"))

    n03 = add_node(tree, "FunctionNodeAlignEulerToVector", "5a.03",
                    "Euler: локальный Z -> нормаль (для поворота куба-разреза)",
                    260, -100)
    n03.axis = 'Z'
    link(tree, n02, "Vector", n03, "Vector")

    n04 = add_node(tree, "GeometryNodeMeshCube", "5a.04",
                    "куб-полупространство (огромный)", 0, 200)
    in_sock(n04, "Size").default_value = (4000.0, 4000.0, 4000.0)

    n05 = add_node(tree, "ShaderNodeVectorMath", "5a.05",
                    "смещение = нормаль * 2000мм (половина куба)",
                    260, 250, operation='SCALE')
    link(tree, n02, "Vector", n05, "Vector")
    in_sock(n05, "Scale").default_value = 2000.0

    n06 = add_node(tree, "ShaderNodeVectorMath", "5a.06",
                    "центр куба A = Точка + смещение", 520, 300, operation='ADD')
    tree.links.new(GI("Точка_на_плоскости"), in_sock(n06, "Vector"))
    link(tree, n05, "Vector", n06, "Vector_001")

    n07 = add_node(tree, "ShaderNodeVectorMath", "5a.07",
                    "центр куба B = Точка - смещение", 520, 100, operation='SUBTRACT')
    tree.links.new(GI("Точка_на_плоскости"), in_sock(n07, "Vector"))
    link(tree, n05, "Vector", n07, "Vector_001")

    n08 = add_node(tree, "GeometryNodeTransform", "5a.08",
                    "куб A на место (поворот+сдвиг)", 780, 300)
    link(tree, n04, "Mesh", n08, "Geometry")
    link(tree, n03, "Rotation", n08, "Rotation")
    link(tree, n06, "Vector", n08, "Translation")

    n09 = add_node(tree, "GeometryNodeTransform", "5a.09",
                    "куб B на место (поворот+сдвиг)", 780, 100)
    link(tree, n04, "Mesh", n09, "Geometry")
    link(tree, n03, "Rotation", n09, "Rotation")
    link(tree, n07, "Vector", n09, "Translation")

    frame1 = make_frame(tree, "1. ДВА КУБА-ПОЛУПРОСТРАНСТВА (по обе стороны от плоскости)",
                         [n02, n03, n04, n05, n06, n07, n08, n09])

    n10 = add_node(tree, "GeometryNodeMeshBoolean", "5a.10",
                    "Часть A (сторона нормали) = Geometry INTERSECT куб A",
                    1080, 250, operation='INTERSECT')
    tree.links.new(GI("Geometry"), in_sock(n10, "Mesh 2"))
    tree.links.new(n08.outputs["Geometry"], in_sock(n10, "Mesh 2"))

    n11 = add_node(tree, "GeometryNodeMeshBoolean", "5a.11",
                    "Часть B (противоположная) = Geometry INTERSECT куб B",
                    1080, 50, operation='INTERSECT')
    tree.links.new(GI("Geometry"), in_sock(n11, "Mesh 2"))
    tree.links.new(n09.outputs["Geometry"], in_sock(n11, "Mesh 2"))

    n12 = _grp(tree, cap_tree, "5a.12", "Закрыть срез части A", 1400, 250)
    tree.links.new(n10.outputs["Mesh"], n12.inputs["Mesh"])

    n13 = _grp(tree, cap_tree, "5a.13", "Закрыть срез части B", 1400, 50)
    tree.links.new(n11.outputs["Mesh"], n13.inputs["Mesh"])

    frame2 = make_frame(tree, "2. РАЗРЕЗ (Boolean INTERSECT, оба операнда в Mesh 2) + КРЫШКИ",
                         [n10, n11, n12, n13])

    tree.links.new(n12.outputs["Mesh"], gout.inputs["Часть_A"])
    tree.links.new(n13.outputs["Mesh"], gout.inputs["Часть_B"])
    return tree


# ----------------------------------------------------------------------
# 3) NK.5_Печать (верхний уровень)
# ----------------------------------------------------------------------

PRINT_INPUTS = (
    ("Соединения_торцов", "Bool", True, None, None),
    ("Запас_до_закладных_мм", "Float", 1.0, 0.1, 5.0),
    ("Ширина_площадки_мм", "Float", 15.0, 14.0, 18.0),
    ("Длина_площадки_мм", "Float", 12.0, 11.0, 15.0),
    ("Высота_площадки_мм", "Float", 5.0, 5.0, 8.0),
    ("Глубина_фальца_мм", "Float", 1.2, 0.8, 1.8),
    ("Ширина_фальца_мм", "Float", 2.4, 1.8, 3.2),
    ("Диаметр_штифта_мм", "Float", 4.0, 3.0, 4.0),
    ("Длина_штифта_мм", "Float", 6.0, 4.0, 8.0),
    ("Глубина_гнезда_мм", "Float", 7.0, 5.0, 10.0),
    ("Зазор_штифта_мм", "Float", 0.15, 0.1, 0.4),
)


def protect_inserts(tree, geometry, plane_point, plane_normal, margin, side, y):
    """Report any feature edge that enters or crosses the cut clearance band."""
    def node(kind, suffix, title, x, dy=0, **properties):
        return add_node(tree, kind, f"V5.{side}{suffix}", title, x, y + dy, **properties)

    attribute = node("GeometryNodeInputNamedAttribute", "a", "Метки закладных", -330, data_type="INT")
    attribute.inputs["Name"].default_value = "nk4_feature"
    separate = node("GeometryNodeSeparateGeometry", "b", "Грани закладных", -120, domain="FACE")
    tree.links.new(geometry, separate.inputs["Geometry"])
    link(tree, attribute, "Attribute_Int", separate, "Selection")
    edges = node("GeometryNodeInputMeshEdgeVertices", "c", "Концы рёбер", -330, -210)
    distances = []
    for i, socket in enumerate(("Position 1", "Position 2")):
        offset = node("ShaderNodeVectorMath", f"d{i}", "Смещение от разреза", -120, -240 - i * 230,
                      operation="SUBTRACT")
        link(tree, edges, socket, offset, "Vector")
        tree.links.new(plane_point, in_sock(offset, "Vector_001"))
        dot = node("ShaderNodeVectorMath", f"e{i}", "Расстояние со знаком", 100, -240 - i * 230,
                   operation="DOT_PRODUCT")
        link(tree, offset, "Vector", dot, "Vector")
        tree.links.new(plane_normal, in_sock(dot, "Vector_001"))
        distances.append(dot)
    negative = node("ShaderNodeMath", "f", "Нижняя граница", 100, -720, operation="MULTIPLY")
    tree.links.new(margin, in_sock(negative, "Value"))
    in_sock(negative, "Value_001").default_value = -1
    checks = []
    for i, (operation, test, limit) in enumerate((
        ("MINIMUM", "LESS_EQUAL", margin),
        ("MAXIMUM", "GREATER_EQUAL", out_sock(negative, "Value")),
    )):
        extreme = node("ShaderNodeMath", f"g{i}", "Ближайший конец ребра", 320, -220 - i * 240,
                       operation=operation)
        for dist, socket in zip(distances, ("Value", "Value_001")):
            link(tree, dist, "Value", extreme, socket)
        check = node("FunctionNodeCompare", f"h{i}", "В пределах запаса", 530, -220 - i * 240,
                     data_type="FLOAT", operation=test)
        link(tree, extreme, "Value", check, "A")
        tree.links.new(limit, in_sock(check, "B"))
        checks.append(check)
    cross = node("FunctionNodeBooleanMath", "i", "Ребро пересекает зону", 760, -220, operation="AND")
    for check, socket in zip(checks, ("Boolean", "Boolean_001")):
        link(tree, check, "Result", cross, socket)
    count = node("GeometryNodeAttributeStatistic", "j", "Число рёбер в зоне реза", 1000, -180,
                 domain="EDGE")
    link(tree, separate, "Selection", count, "Geometry")
    link(tree, cross, "Boolean", count, "Attribute")
    ok = node("FunctionNodeCompare", "k", "Закладные вне разреза", 1220, -180,
              data_type="FLOAT", operation="EQUAL")
    in_sock(ok, "B").default_value = 0
    link(tree, count, "Sum", ok, "A")
    return ok


def build_print(cut_tree):
    tree = new_group(PRINT_NAME)
    add_input(tree, "Перед", "NodeSocketGeometry")
    add_input(tree, "Зад", "NodeSocketGeometry")
    add_input(tree, "Точка_A", "NodeSocketVector")
    add_input(tree, "Точка_B", "NodeSocketVector")
    add_input(tree, "Печать_X_мм", "NodeSocketFloat", default=256.0, min_value=150.0, max_value=400.0,
              description="Рабочая зона принтера по X (см. docs - Elegoo Centauri Carbon).")
    add_input(tree, "Печать_Y_мм", "NodeSocketFloat", default=256.0, min_value=150.0, max_value=400.0)
    add_input(tree, "Печать_Z_мм", "NodeSocketFloat", default=256.0, min_value=150.0, max_value=400.0)
    add_input(tree, "Зазор_реза_мм", "NodeSocketFloat", default=5.0, min_value=0.0, max_value=15.0,
              description="Запас, чтобы сегмент точно поместился в рабочую зону.")
    add_input(tree, "Наклон_шва_град", "NodeSocketFloat", default=12.0, min_value=0.0, max_value=25.0,
              description="Наклон плоскости разреза от горизонтали - делает стык менее заметным "
                           "и увеличивает площадь склейки.")
    for name, kind, value, low, high in PRINT_INPUTS:
        description = ("Минимальное расстояние от полной закладной до разреза"
                       if name == "Запас_до_закладных_мм"
                       else "Параметр пересборки торцевых соединений через build_print_pipeline")
        add_input(tree, name, "NodeSocket" + kind, default=value, min_value=low, max_value=high,
                  description=description)
    add_output(tree, "Точка_на_плоскости", "NodeSocketVector")
    add_output(tree, "Нормаль_плоскости", "NodeSocketVector")
    add_output(tree, "VIS_Вместе", "NodeSocketGeometry")
    add_output(tree, "Перед_Низ", "NodeSocketGeometry")
    add_output(tree, "Перед_Верх", "NodeSocketGeometry", "Пусто, если сегмент не нужен (накладка помещается целиком).")
    add_output(tree, "Зад_Низ", "NodeSocketGeometry")
    add_output(tree, "Зад_Верх", "NodeSocketGeometry")
    add_output(tree, "Число_сегментов", "NodeSocketInt")
    add_output(tree, "Провер_ВСЕ_OK", "NodeSocketBool")
    add_output(tree, "Провер_Отчёт", "NodeSocketString")

    gin = tree.nodes.new("NodeGroupInput")
    gin.name = "5.01 Вход"; gin.label = "5.01 Входные параметры"; gin.location = (-500, 300)
    gout = tree.nodes.new("NodeGroupOutput")
    gout.name = "5.99 Выход"; gout.label = "5.99 Выход"; gout.location = (3200, 300)

    def GI(name):
        return gin.outputs[name]

    # ------------------------------------------------------------------
    # 1. СКОЛЬКО СЕГМЕНТОВ НУЖНО (макс. 2 в этой версии)
    # ------------------------------------------------------------------
    n02 = add_node(tree, "ShaderNodeVectorMath", "5.02",
                    "H = расстояние Точка_A - Точка_B", 0, 500, operation='DISTANCE')
    tree.links.new(GI("Точка_A"), in_sock(n02, "Vector"))
    tree.links.new(GI("Точка_B"), in_sock(n02, "Vector_001"))

    n03 = add_node(tree, "ShaderNodeMath", "5.03",
                    "usable = Печать_Z_мм - Зазор_реза_мм", 0, 350, operation='SUBTRACT')
    tree.links.new(GI("Печать_Z_мм"), in_sock(n03, "Value"))
    tree.links.new(GI("Зазор_реза_мм"), in_sock(n03, "Value_001"))

    n04 = add_node(tree, "ShaderNodeMath", "5.04", "H / usable", 260, 420, operation='DIVIDE')
    link(tree, n02, "Value", n04, "Value")
    link(tree, n03, "Value", n04, "Value_001")

    n05 = add_node(tree, "ShaderNodeMath", "5.05", "ceil(H/usable)", 520, 420, operation='CEIL')
    link(tree, n04, "Value", n05, "Value")

    n06 = add_node(tree, "ShaderNodeMath", "5.06", "не больше 2 (макс. в этой версии)",
                    780, 420, operation='MINIMUM')
    link(tree, n05, "Value", n06, "Value")
    in_sock(n06, "Value_001").default_value = 2.0

    n07 = add_node(tree, "ShaderNodeMath", "5.07", "не меньше 1", 1040, 420, operation='MAXIMUM')
    link(tree, n06, "Value", n07, "Value")
    in_sock(n07, "Value_001").default_value = 1.0

    n08 = add_node(tree, "FunctionNodeFloatToInt", "5.08", "Число_сегментов -> Int", 1300, 420)
    link(tree, n07, "Value", n08, "Float")

    n09 = add_node(tree, "FunctionNodeCompare", "5.09", "нужен разрез? (сегментов >= 2)",
                    1300, 250, data_type='INT', operation='GREATER_EQUAL')
    link(tree, n08, "Integer", n09, "A_INT")
    in_sock(n09, "B_INT").default_value = 2

    frame1 = make_frame(tree, "1. СКОЛЬКО СЕГМЕНТОВ НУЖНО (H / рабочая зона принтера, макс. 2)",
                         [n02, n03, n04, n05, n06, n07, n08, n09])

    # ------------------------------------------------------------------
    # 2. ПЛОСКОСТЬ РАЗРЕЗА: высота (посередине) + наклон
    # ------------------------------------------------------------------
    n10 = add_node(tree, "ShaderNodeMath", "5.10", "высота разреза = H / Число_сегментов",
                    0, 100, operation='DIVIDE')
    link(tree, n02, "Value", n10, "Value")
    link(tree, n08, "Integer", n10, "Value_001")

    n11 = add_node(tree, "ShaderNodeCombineXYZ", "5.11",
                    "Точка_на_плоскости = (0, 0, высота_разреза)", 260, 100)
    link(tree, n10, "Value", n11, "Z")

    n12 = add_node(tree, "ShaderNodeMath", "5.12", "наклон -> рад", 0, -50, operation='RADIANS')
    tree.links.new(GI("Наклон_шва_град"), in_sock(n12, "Value"))

    n13 = add_node(tree, "ShaderNodeCombineXYZ", "5.13", "Euler(Y=наклон)", 260, -50)
    link(tree, n12, "Value", n13, "Y")

    n14 = add_node(tree, "FunctionNodeRotateVector", "5.14",
                    "нормаль = поворот (0,0,1) на наклон вокруг Y", 520, 0)
    n14v = add_node(tree, "FunctionNodeInputVector", "5.14v", "(0,0,1)", 260, -180, vector=(0.0, 0.0, 1.0))
    link(tree, n14v, "Vector", n14, "Vector")
    n13e = add_node(tree, "FunctionNodeEulerToRotation", "5.13e", "Euler -> Rotation", 400, -80)
    link(tree, n13, "Vector", n13e, "Euler")
    link(tree, n13e, "Rotation", n14, "Rotation")

    frame2 = make_frame(tree, "2. ПЛОСКОСТЬ РАЗРЕЗА (высота посередине + наклон для незаметности шва)",
                         [n10, n11, n12, n13, n13e, n14, n14v])

    # ------------------------------------------------------------------
    # 3. РАЗРЕЗ Перед и Зад
    # ------------------------------------------------------------------
    cutF = _grp(tree, cut_tree, "5.15", "Разрез: Перед", 800, 300)
    tree.links.new(GI("Перед"), cutF.inputs["Geometry"])
    tree.links.new(n11.outputs["Vector"], cutF.inputs["Точка_на_плоскости"])
    tree.links.new(n14.outputs["Vector"], cutF.inputs["Нормаль_плоскости"])

    cutB = _grp(tree, cut_tree, "5.16", "Разрез: Зад", 800, 100)
    tree.links.new(GI("Зад"), cutB.inputs["Geometry"])
    tree.links.new(n11.outputs["Vector"], cutB.inputs["Точка_на_плоскости"])
    tree.links.new(n14.outputs["Vector"], cutB.inputs["Нормаль_плоскости"])

    guarded = [protect_inserts(tree, GI(name), n11.outputs["Vector"], n14.outputs["Vector"],
                               GI("Запас_до_закладных_мм"), side, -1050 - 950 * i)
               for i, (name, side) in enumerate((("Перед", "F"), ("Зад", "B")))]
    clear = add_node(tree, "FunctionNodeBooleanMath", "V5.8", "Обе половины готовы к разрезу",
                     1410, -900, operation="AND")
    for safe, socket in zip(guarded, ("Boolean", "Boolean_001")):
        link(tree, safe, "Result", clear, socket)
    require = add_node(tree, "GeometryNodeSwitch", "V5.9", "Защита при активном разрезе",
                       1620, -900, input_type="BOOLEAN")
    in_sock(require, "False").default_value = True
    link(tree, n09, "Result", require, "Switch")
    link(tree, clear, "Boolean", require, "True")

    frame3 = make_frame(
        tree, "3. РАЗРЕЗ ПЕРЕД И ЗАД (Group: NK.5a_Разрез_с_крышкой - плоский срез, без "
        "паза/шипа - см. правки 220926)", [cutF, cutB])

    # ------------------------------------------------------------------
    # 4. ВЫБОР: если сегмент не нужен - взять целую деталь / пусто
    # ------------------------------------------------------------------
    swFL = add_node(tree, "GeometryNodeSwitch", "5.17", "Перед_Низ: разрез?B(+гребень), иначе целиком",
                     1150, 350, input_type='GEOMETRY')
    link(tree, n09, "Result", swFL, "Switch_001")  # GEOMETRY -> Switch_001, не Switch! (см. докстринг/докc)
    tree.links.new(GI("Перед"), in_sock(swFL, "False_006"))
    tree.links.new(cutF.outputs["Часть_B"], in_sock(swFL, "True_006"))

    swFH = add_node(tree, "GeometryNodeSwitch", "5.18", "Перед_Верх: разрез?A(-впадина), иначе пусто",
                     1150, 200, input_type='GEOMETRY')
    link(tree, n09, "Result", swFH, "Switch_001")  # GEOMETRY -> Switch_001, не Switch! (см. докстринг/докc)
    tree.links.new(cutF.outputs["Часть_A"], in_sock(swFH, "True_006"))
    # False_006 не подключаем - остаётся пустая геометрия

    swBL = add_node(tree, "GeometryNodeSwitch", "5.19", "Зад_Низ: разрез?B(+гребень), иначе целиком",
                     1150, 50, input_type='GEOMETRY')
    link(tree, n09, "Result", swBL, "Switch_001")  # GEOMETRY -> Switch_001, не Switch! (см. докстринг/докc)
    tree.links.new(GI("Зад"), in_sock(swBL, "False_006"))
    tree.links.new(cutB.outputs["Часть_B"], in_sock(swBL, "True_006"))

    swBH = add_node(tree, "GeometryNodeSwitch", "5.20", "Зад_Верх: разрез?A(-впадина), иначе пусто",
                     1150, -100, input_type='GEOMETRY')
    link(tree, n09, "Result", swBH, "Switch_001")  # GEOMETRY -> Switch_001, не Switch! (см. докстринг/докc)
    tree.links.new(cutB.outputs["Часть_A"], in_sock(swBH, "True_006"))

    frame4 = make_frame(tree, "4. ЕСЛИ РАЗРЕЗ НЕ НУЖЕН - ВЕРНУТЬ ЦЕЛИКОМ / ПУСТО",
                         [swFL, swFH, swBL, swBH])

    # ------------------------------------------------------------------
    # 5. ИТОГ: VIS + проверки + отчёт
    # ------------------------------------------------------------------
    vjoin = add_node(tree, "GeometryNodeJoinGeometry", "5.21", "VIS_Вместе", 1910, 150)
    final = []
    for i, src in enumerate((swFL, swFH, swBL, swBH)):
        publish = add_node(tree, "GeometryNodeSwitch", f"5.21.{i}", "Результат безопасного разреза",
                           1690, 640 - 210 * i, input_type="GEOMETRY")
        link(tree, require, "Output", publish, "Switch")
        link(tree, src, "Output_006", publish, "True_006")
        output = out_sock(publish, "Output_006")
        tree.links.new(output, vjoin.inputs["Geometry"])
        final.append(output)

    def watertight_check(num, label, x, y, geo_socket):
        en = add_node(tree, "GeometryNodeInputMeshEdgeNeighbors", num + "a",
                       "кол-во граней/ребро", x, y)
        cmp = add_node(tree, "FunctionNodeCompare", num + "b", "ребро граничное?",
                        x + 260, y, data_type='INT', operation='NOT_EQUAL')
        link(tree, en, "Face Count", cmp, "A_INT")
        in_sock(cmp, "B_INT").default_value = 2
        stat = add_node(tree, "GeometryNodeAttributeStatistic", num + "c",
                         "сумма граничных рёбер", x + 520, y, domain='EDGE')
        tree.links.new(geo_socket, in_sock(stat, "Geometry"))
        link(tree, cmp, "Result", stat, "Attribute")
        ok = add_node(tree, "FunctionNodeCompare", num + "d", "== 0 ?", x + 780, y,
                       data_type='FLOAT', operation='EQUAL')
        link(tree, stat, "Sum", ok, "A")
        in_sock(ok, "B").default_value = 0.0
        return stat, ok

    stat_fl, ok_fl = watertight_check("V5.1", "wt", 1500, 700, out_sock(swFL, "Output_006"))
    stat_fh, ok_fh = watertight_check("V5.2", "wt", 1500, 500, out_sock(swFH, "Output_006"))
    stat_bl, ok_bl = watertight_check("V5.3", "wt", 1500, 300, out_sock(swBL, "Output_006"))
    stat_bh, ok_bh = watertight_check("V5.4", "wt", 1500, 100, out_sock(swBH, "Output_006"))

    a1 = add_node(tree, "FunctionNodeBooleanMath", "V5.5", "AND(fl,fh)", 2600, 600, operation='AND')
    link(tree, ok_fl, "Result", a1, "Boolean")
    link(tree, ok_fh, "Result", a1, "Boolean_001")
    a2 = add_node(tree, "FunctionNodeBooleanMath", "V5.6", "AND(bl,bh)", 2600, 400, operation='AND')
    link(tree, ok_bl, "Result", a2, "Boolean")
    link(tree, ok_bh, "Result", a2, "Boolean_001")
    a3 = add_node(tree, "FunctionNodeBooleanMath", "V5.7", "ИТОГ: все 4 сегмента замкнуты",
                  2860, 500, operation='AND')
    link(tree, a1, "Boolean", a3, "Boolean")
    link(tree, a2, "Boolean", a3, "Boolean_001")

    frame5 = make_frame(
        tree, "5. ПРОВЕРКА ЗАМКНУТОСТИ ВСЕХ 4 ВЫХОДОВ (пустые - тривиально проходят: sum(0 рёбер)=0)",
        [ok_fl, ok_fh, ok_bl, ok_bh, a1, a2, a3])

    rep1 = add_node(tree, "FunctionNodeValueToString", "5.22", "сегментов -> строка", 2600, 200)
    link(tree, n08, "Integer", rep1, "Value")
    in_sock(rep1, "Decimals").default_value = 0
    rep_join = add_node(tree, "GeometryNodeStringJoin", "5.23", "'сегментов: ' + N", 2860, 200)
    in_sock(rep_join, "Delimiter").default_value = ""
    strconst = add_node(tree, "FunctionNodeInputString", "5.22s", "'Сегментов на половину: '", 2600, 100)
    strconst.string = "Сегментов на половину: "
    tree.links.new(strconst.outputs["String"], rep_join.inputs["Strings"])
    tree.links.new(rep1.outputs["String"], rep_join.inputs["Strings"])

    tree.links.new(vjoin.outputs["Geometry"], gout.inputs["VIS_Вместе"])
    for output, name in zip(final, ("Перед_Низ", "Перед_Верх", "Зад_Низ", "Зад_Верх")):
        tree.links.new(output, gout.inputs[name])
    tree.links.new(n11.outputs["Vector"], gout.inputs["Точка_на_плоскости"])
    tree.links.new(n14.outputs["Vector"], gout.inputs["Нормаль_плоскости"])
    tree.links.new(n08.outputs["Integer"], gout.inputs["Число_сегментов"])
    verdict = add_node(tree, "FunctionNodeBooleanMath", "V5.10", "Замкнутость и защита закладных",
                       3150, 500, operation="AND")
    link(tree, a3, "Boolean", verdict, "Boolean")
    link(tree, require, "Output", verdict, "Boolean_001")
    tree.links.new(verdict.outputs["Boolean"], gout.inputs["Провер_ВСЕ_OK"])
    report = add_node(tree, "GeometryNodeSwitch", "V5.11", "Отчёт разреза", 3150, 170,
                      input_type="STRING")
    in_sock(report, "False").default_value = "Закладная в зоне разреза: пересоберите через build_print_pipeline"
    link(tree, require, "Output", report, "Switch")
    link(tree, rep_join, "String", report, "True")
    tree.links.new(out_sock(report, "Output"), gout.inputs["Провер_Отчёт"])
    gout.location.x = 3440

    return tree


def build_all_groups():
    cap_tree = build_cap()
    cut_tree = build_cut(cap_tree)
    print_tree = build_print(cut_tree)
    return print_tree



@dataclass(frozen=True)
class JointDimensions:
    pad: tuple
    lap_depth: float
    lap_width: float
    pin_diameter: float
    pin_length: float
    bore_depth: float
    pin_clearance: float

    @classmethod
    def from_node(cls, node):
        values = [node.inputs[name].default_value for name, *_ in PRINT_INPUTS[2:]]
        joint = cls(tuple(values[:3]), *values[3:])
        if (joint.bore_depth <= joint.pin_length or joint.bore_depth >= joint.pad[1]
                or joint.pin_diameter + joint.pin_clearance >= joint.pad[2]):
            raise ValueError("Штифт, гнездо и площадка торцевого соединения несовместимы")
        return joint


@dataclass
class PrintResult:
    halves: list
    segments: dict
    point: object
    normal: object
    margin: float
    relocations: list


def evaluate_output(host, master, geometry, fields=()):
    """Read an evaluated output and optional constant fields as a temporary mesh."""
    output = next(n for n in master.nodes if n.bl_idname == "NodeGroupOutput")
    original = output.inputs["Geometry"].links[0].from_socket
    temporary = []
    try:
        for name, field, kind in fields:
            store = master.nodes.new("GeometryNodeStoreNamedAttribute")
            temporary.append(store)
            store.data_type = kind
            store.domain = "POINT"
            store.inputs["Name"].default_value = name
            master.links.new(geometry, store.inputs["Geometry"])
            master.links.new(field, in_sock(store, "Value"))
            geometry = store.outputs["Geometry"]
        master.links.new(geometry, output.inputs["Geometry"])
        bpy.context.view_layer.update()
        evaluated = host.evaluated_get(bpy.context.evaluated_depsgraph_get())
        return bpy.data.meshes.new_from_object(evaluated)
    finally:
        master.links.new(original, output.inputs["Geometry"])
        for store in temporary:
            master.nodes.remove(store)


def read_plane(host, master, body, node):
    fields = (("nk5_plane", node.outputs["Точка_на_плоскости"], "FLOAT_VECTOR"),
              ("nk5_normal", node.outputs["Нормаль_плоскости"], "FLOAT_VECTOR"),
              ("nk5_count", node.outputs["Число_сегментов"], "INT"))
    mesh = evaluate_output(host, master, body, fields)
    try:
        if not mesh.vertices:
            raise ValueError("Группа 3 вернула пустую оболочку")
        return (mesh.attributes["nk5_plane"].data[0].vector.copy(),
                mesh.attributes["nk5_normal"].data[0].vector.copy(),
                mesh.attributes["nk5_count"].data[0].value)
    finally:
        bpy.data.meshes.remove(mesh)


def relocate_mounts(baselines, point, normal, margin, segment_count):
    """Plan positions against the actual cut without opening either shell."""
    import build_group4_inserts as inserts

    regular = [inserts.standard_entries(side) for side in range(2)]
    longitudinal = inserts.lengthwise_ports(baselines)
    relocations = []
    if segment_count == 1:
        return regular, longitudinal, relocations
    coords = [[v.co.copy() for v in mesh.vertices] for mesh in baselines]
    trees = [inserts.mesh_bvh(mesh) for mesh in baselines]
    occupied = [set(), set()]
    placed = []
    height = max(v.z for v in coords[0]) - min(v.z for v in coords[0])

    def measure(recipes):
        bounds = []
        for side, (factor, phi, kind) in recipes:
            mount = inserts.mount_geometry(baselines[side], trees[side], coords[side],
                                          factor, phi, kind, None)
            position, rotation, vertices, perimeter = mount[1], mount[4], mount[5], mount[9]
            world = [position + rotation @ p for p in vertices]
            signed = [(p - point).dot(normal) for p in world]
            surface = BVHTree.FromPolygons(world, mount[6])
            bounds.append((min(signed), max(signed), (position - point).dot(normal),
                           set(perimeter), surface))
        return bounds

    def choose_side(bounds):
        if all(info[0] >= margin for info in bounds):
            return 1
        if all(info[1] <= -margin for info in bounds):
            return -1
        return 0

    def candidates_fit(recipes, bounds):
        surfaces = []
        for (side, _), info in zip(recipes, bounds):
            surface = info[4]
            if (occupied[side] & info[3] or surface.overlap(trees[1 - side])
                    or any(surface.overlap(other) for other in (*placed, *surfaces))):
                return False
            surfaces.append(surface)
        return True

    def resolve(nominal, make_recipes):
        recipes = make_recipes(nominal)
        bounds = measure(recipes)
        segment = choose_side(bounds)
        if not segment:
            original = recipes
            preferred = 1 if sum(info[2] for info in bounds) >= 0 else -1
            for sign in (preferred, -preferred):
                for step in range(1, 81):
                    target = nominal + sign * step * 0.5 / height
                    if not 0.04 < target < 0.96:
                        break
                    try:
                        trial = make_recipes(target)
                        trial_bounds = measure(trial)
                    except ValueError:
                        continue
                    if choose_side(trial_bounds) == sign and candidates_fit(trial, trial_bounds):
                        recipes, bounds = trial, trial_bounds
                        for (side, (_, phi, kind)), (_, (new_factor, _, _)) in zip(original, trial):
                            feature = kind if isinstance(kind, int) else kind[0]
                            relocations.append((side, feature, phi, nominal, new_factor, sign))
                        segment = sign
                        break
                if segment:
                    break
            if not segment:
                raise ValueError(f"Нет места для переноса закладной Factor={nominal:.3f}")
        if any(occupied[side] & info[3] for (side, _), info in zip(recipes, bounds)):
            raise ValueError(f"Пересечение посадочных контуров при Factor={nominal:.3f}")
        for (side, _), info in zip(recipes, bounds):
            occupied[side].update(info[3])
            placed.append(info[4])
        return recipes

    for side, entries in enumerate(regular):
        for i, (factor, phi, kind) in enumerate(entries):
            picked = resolve(factor, lambda value: [(side, (value, phi, kind))])
            entries[i] = picked[0][1]
    for i, factor in enumerate((0.25, 0.5, 0.75)):
        def pair(value):
            return [(side, recipes[0]) for side, recipes in enumerate(
                inserts.lengthwise_ports(baselines, (value,))
            )]

        for side, recipe in resolve(factor, pair):
            longitudinal[side][i] = recipe
    return regular, longitudinal, relocations


def build_print_pipeline(shell, sources, materials, parameters=None):
    """Build 1→2→3→4→5, relocating complete welded mounts before cutting.

    The node group cuts prepared halves. Python regenerates the curved ports
    upstream for a new plane and welds the transverse joints after capping.
    """
    import build_group4_inserts as inserts

    host, _, master, g1, _, g3 = shell
    master.use_fake_user = True
    baselines = [inserts.grouped_surface(shell, name) for name in inserts.SHELLS]
    for mesh in baselines:
        inserts.recalculate_normals(mesh)
    group = master.nodes.new("GeometryNodeGroup")
    group.node_tree = build_all_groups()
    group.location = (500, -480)
    for name in ("Точка_A", "Точка_B"):
        master.links.new(g1.outputs[name], group.inputs[name])
    for name, value in (parameters or {}).items():
        group.inputs[name].default_value = value

    point, normal, count = read_plane(host, master, g3.outputs["Перед"], group)
    margin = group.inputs["Запас_до_закладных_мм"].default_value
    regular, longitudinal, relocations = relocate_mounts(baselines, point, normal, margin, count)

    anchors, halves, templates = [], [], []
    for side, (name, mesh) in enumerate(zip(inserts.SHELLS, baselines)):
        obj, template = inserts.prepare_half(mesh, name, side, anchors, sources, materials,
                                             longitudinal[side], entries=regular[side])
        halves.append(obj)
        templates.append(template)
    attachments = inserts.point_mesh("Точки_крепления", anchors, sources)
    group4 = inserts.build_inserts(templates)
    originals = inserts.copy_inputs(halves, sources)
    input_nodes = []
    for side, (name, obj) in enumerate(zip(inserts.SHELLS, halves)):
        inserts.bake(obj, originals[1 - side], side, group4, attachments)
        info = master.nodes.new("GeometryNodeObjectInfo")
        info.inputs["Object"].default_value = obj
        input_nodes.append(info)
        master.links.new(info.outputs["Geometry"], group.inputs[name])
    if count == 1:
        enforce_print_volume(group, halves)
        return PrintResult(halves, {obj.name + "_Низ": obj for obj in halves},
                           point, normal, margin, relocations)

    # Cut the closed stock before putting the inserts on their final
    # segments. The cut transfers the marked port faces, not a resampled
    # version of the bore, fillet, pin or their curved transitions.
    try:
        for reader, stock in zip(input_nodes, originals):
            reader.inputs["Object"].default_value = stock
        stock_segments = cut_stock(host, master, group, inserts.SHELLS)
    finally:
        for reader, half in zip(input_nodes, halves):
            reader.inputs["Object"].default_value = half

    segments = {}
    use_joints = group.inputs["Соединения_торцов"].default_value
    joint = JointDimensions.from_node(group) if use_joints else None
    for side, (name, angles) in enumerate(zip(inserts.SHELLS, (((90, 90),), ((180, 180), (270, 270))))):
        keys = [name + "_" + end for end in ("Низ", "Верх")]
        meshes = [stock_segments[key] for key in keys]
        if use_joints:
            # Locate the paired ports on the bare cut wall. Weld the
            # original inserts first so existing ports remain occupied.
            joint_ports = [inserts.cut_ports(meshes[1], point, normal, angles, upper=bool(end))
                           for end in range(2)]
        mounted = weld_cut_mounts(meshes, keys, halves[side], attachments,
                                  sources, point, normal, margin)
        if use_joints:
            anchors, candidates, local_templates = [], [], []
            for end, (key, previous) in enumerate(zip(keys, mounted)):
                mesh = previous.data
                bpy.data.objects.remove(previous, do_unlink=True)
                candidate, template = inserts.prepare_half(mesh, key, end, anchors, sources,
                                                          materials, joint_ports[end], cut=True,
                                                          joint=joint)
                candidates.append(candidate)
                local_templates.append(template)
            fasteners = inserts.build_inserts(local_templates, "NK.4_Торцы_" + name)
            points = inserts.point_mesh("Точки_крепления_" + name, anchors, sources)
            capped_inputs = inserts.copy_inputs(candidates, sources)
            for end, obj in enumerate(candidates):
                inserts.bake(obj, capped_inputs[1 - end], end, fasteners, points)
        else:
            candidates = mounted
        for key, obj in zip(keys, candidates):
            obj["nk4_segment"] = key
            segments[key] = obj

    enforce_print_volume(group, segments.values())
    return PrintResult(halves, segments, point, normal, margin, relocations)


def cut_stock(host, master, group, sides):
    from build_group4_inserts import recalculate_normals, stats

    meshes = {}
    for name in sides:
        for end in ("Низ", "Верх"):
            key = name + "_" + end
            geometry = group.outputs[key]
            mesh = evaluate_output(host, master, geometry,
                                   (("nk5_ok", group.outputs["Провер_ВСЕ_OK"], "BOOLEAN"),))
            bad, _ = stats(mesh)
            if not mesh.vertices or bad or not mesh.attributes["nk5_ok"].data[0].value:
                raise RuntimeError(f"{key}: небезопасный разрез, незамкнутые рёбра={bad}")
            recalculate_normals(mesh)
            meshes[key] = mesh
    return meshes


def weld_cut_mounts(meshes, keys, half, anchors, sources, point, normal, margin):
    import build_group4_inserts as inserts

    source = half.data
    marks = source.attributes[inserts.ATTACHMENT].data
    seam = source.attributes[inserts.SEAM].data
    perimeters, vertices = {}, {}
    for polygon in source.polygons:
        i = marks[polygon.index].value
        if i:
            vertices.setdefault(i, set()).update(polygon.vertices)
    distances = {}
    for i, indices in vertices.items():
        distances[i] = [(source.vertices[v].co - point).dot(normal) for v in indices]
        perimeters[i] = [source.vertices[v].co.copy() for v in indices if seam[v].value]

    keep = [set(), set()]
    for i, signed in distances.items():
        if min(signed) >= margin - 0.001:
            keep[1].add(i)
        elif max(signed) <= -margin + 0.001:
            keep[0].add(i)
        else:
            raise RuntimeError(f"Закладная {i} пересекает плоскость реза")

    objects, profiles = [], []
    for end, (key, stock) in enumerate(zip(keys, meshes)):
        mark_cut_ports(stock, {i: perimeters[i] for i in keep[end]})
        profile = retain_mount_surfaces(source, keep[end], "Профили сегмента — " + key, sources)
        profiles.append(profile)
        obj = bpy.data.objects.new(key, stock)
        bpy.context.collection.objects.link(obj)
        objects.append(obj)

    group = inserts.build_inserts(profiles, "NK.4_Закладные_сегментов_" + keys[0], world_space=True)
    # Give the saved welding nodes their own immutable stock objects.
    stock_inputs = []
    for obj in objects:
        original = bpy.data.objects.new("До закладных — " + obj.name, obj.data.copy())
        sources.objects.link(original)
        stock_inputs.append(original)
    for end, obj in enumerate(objects):
        if keep[end]:
            inserts.bake(obj, stock_inputs[1 - end], end, group, anchors)
    return objects


def retain_mount_surfaces(mesh, keep, name, collection):
    import build_group4_inserts as inserts

    attachments = mesh.attributes[inserts.ATTACHMENT].data
    features = mesh.attributes[inserts.PART].data
    weld = mesh.attributes[inserts.SEAM].data
    vertices, faces, seams, part_ids, attach_ids, materials = [], [], [], [], [], []
    indices = {}
    for polygon in mesh.polygons:
        i = attachments[polygon.index].value
        if i not in keep:
            continue
        face = []
        for v in polygon.vertices:
            key = (i, v)
            if key not in indices:
                indices[key] = len(vertices)
                vertices.append(mesh.vertices[v].co.copy())
                seams.append(weld[v].value)
            face.append(indices[key])
        faces.append(face)
        part_ids.append(features[polygon.index].value)
        attach_ids.append(i)
        materials.append(polygon.material_index)

    obj = inserts.mesh_object(name, vertices, faces, collection)
    for material in mesh.materials:
        obj.data.materials.append(material)
    for polygon, index in zip(obj.data.polygons, materials):
        polygon.material_index = index
    for attr, kind, domain, values in (
        (inserts.SEAM, "BOOLEAN", "POINT", seams),
        (inserts.PART, "INT", "FACE", part_ids),
        (inserts.ATTACHMENT, "INT", "FACE", attach_ids),
    ):
        inserts.attribute(obj.data, attr, kind, domain, values)
    return obj


def mark_cut_ports(mesh, perimeters):
    from build_group4_inserts import REMOVE, SEAM, attribute

    tree = KDTree(len(mesh.vertices))
    for vertex in mesh.vertices:
        tree.insert(vertex.co, vertex.index)
    tree.balance()
    remove = [False] * len(mesh.polygons)
    weld = [False] * len(mesh.vertices)
    for index, loop in perimeters.items():
        matches = [tree.find(p) for p in loop]
        boundary = {i for _, i, _ in matches}
        if len(boundary) != len(loop) or any(distance > 0.003 for _, _, distance in matches):
            raise RuntimeError(f"Контур закладной {index} изменился при разрезе")
        faces = [face for face in mesh.polygons if set(face.vertices) <= boundary]
        if not faces or set().union(*(set(face.vertices) for face in faces)) != boundary:
            raise RuntimeError(f"Грани порта закладной {index} изменились при разрезе")
        for face in faces:
            remove[face.index] = True
        for (_, vertex, _), position in zip(matches, loop):
            weld[vertex] = True
            mesh.vertices[vertex].co = position
    attribute(mesh, REMOVE, "BOOLEAN", "FACE", remove)
    attribute(mesh, SEAM, "BOOLEAN", "POINT", weld)
    mesh.update()


def enforce_print_volume(group, objects):
    """Reject segments that exceed the configured print volume."""
    limits = [group.inputs[f"Печать_{axis}_мм"].default_value for axis in "XYZ"]
    for obj in objects:
        for axis, limit in enumerate(limits):
            values = [v.co[axis] for v in obj.data.vertices]
            span = max(values) - min(values)
            if span > limit + 0.01:
                raise ValueError(f"{obj.name}: {span:.2f} мм по {'XYZ'[axis]}, доступно {limit:.2f} мм")


if __name__ == "__main__":
    print_tree = build_all_groups()
    print("OK: '%s' собрана, узлов=%d" % (PRINT_NAME, len(print_tree.nodes)))
