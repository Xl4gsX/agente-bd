"""Exportadores del diagrama E-R: SVG, DOT y Dia.

Los archivos de Dia se generan como XML comprimido con gzip. El formato es
compatible con objetos estandar (caja, linea, poligono y texto) para que el
diagrama pueda abrirse y editarse en Dia sin depender de plugins.
"""

from __future__ import annotations

import gzip
from typing import List
from xml.sax.saxutils import escape

from .er import ERDiagram, EREdge, ERNode
from .layout import MAX_ROWS, canvas

SVG_NS = "http://www.w3.org/2000/svg"
DIA_NS = "http://www.lysator.liu.se/~alla/dia/"
FONT = "Segoe UI, Arial, sans-serif"
CM = 0.0264583333


# ---------------------------------------------------------------------------
# SVG
# ---------------------------------------------------------------------------
def to_svg(diagram: ERDiagram) -> str:
    width, height = canvas(diagram)
    parts: List[str] = [
        f'<?xml version="1.0" encoding="UTF-8"?>',
        f'<svg xmlns="{SVG_NS}" width="{width:.0f}" height="{height:.0f}" '
        f'viewBox="0 0 {width:.0f} {height:.0f}">',
        "<defs>",
        '<style><![CDATA[',
        f".title {{ font-family: {FONT}; font-size: 20px; font-weight: 600; fill: #0f172a; }}",
        f".node-title {{ font-family: {FONT}; font-size: 13px; font-weight: 600; fill: #0f172a; }}",
        f".attr {{ font-family: {FONT}; font-size: 11px; fill: #334155; }}",
        f".edge {{ stroke: #64748b; stroke-width: 1.5; fill: none; }}",
        f".edge.weak {{ stroke-dasharray: 6 4; }}",
        f".card {{ font-family: {FONT}; font-size: 11px; font-weight: 600; fill: #1e293b; }}",
        "]]></style>",
        "</defs>",
        f'<rect x="0" y="0" width="{width:.0f}" height="{height:.0f}" fill="#f8fafc"/>',
        f'<text x="24" y="34" class="title">{escape(diagram.title)}</text>',
    ]

    for edge in diagram.edges:
        if len(edge.points) < 2:
            continue
        (x1, y1), (x2, y2) = edge.points[0], edge.points[-1]
        css = "edge weak" if edge.weak else "edge"
        parts.append(
            f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" class="{css}"/>'
        )
        label = f"{edge.card_a}:{edge.card_b} {edge.label}"
        parts.append(
            f'<text x="{edge.label_x:.1f}" y="{edge.label_y:.1f}" class="card" '
            f'text-anchor="middle" paint-order="stroke" stroke="#f8fafc" stroke-width="3">'
            f"{escape(label)}</text>"
        )

    for node in diagram.nodes:
        parts.extend(_svg_node(node))

    parts.append("</svg>")
    return "\n".join(parts) + "\n"


def _svg_node(node: ERNode) -> List[str]:
    x, y, w, h = node.x, node.y, node.width, node.height
    header_fill = "#fef3c7" if node.weak else "#e2e8f0"
    stroke = "#b45309" if node.weak else "#334155"
    parts = [
        f'<g id="{escape(node.key)}">',
        f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="6" '
        f'fill="#ffffff" stroke="{stroke}" stroke-width="1.5"/>',
        f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="36" rx="6" '
        f'fill="{header_fill}" stroke="{stroke}" stroke-width="1.5"/>',
        f'<text x="{x + 12:.1f}" y="{y + 23:.1f}" class="node-title">'
        f"{escape(_truncate(node.name, 30))}</text>",
    ]
    shown = node.attributes[:MAX_ROWS]
    for index, attr in enumerate(shown):
        label = str(attr.get("label") or attr.get("key") or "")
        prefix = "PK " if attr.get("pk") else ""
        if attr.get("multivalued"):
            prefix = (prefix + "MV ").strip() + " "
        text = f"{prefix}{label}"
        parts.append(
            f'<text x="{x + 14:.1f}" y="{y + 54 + index * 22:.1f}" class="attr">'
            f"{escape(_truncate(text, 34))}</text>"
        )
    if len(node.attributes) > MAX_ROWS:
        remaining = len(node.attributes) - MAX_ROWS
        parts.append(
            f'<text x="{x + 14:.1f}" y="{y + 54 + MAX_ROWS * 22:.1f}" class="attr">'
            f"+{remaining} atributo(s) mas</text>"
        )
    parts.append("</g>")
    return parts


# ---------------------------------------------------------------------------
# DOT (Graphviz)
# ---------------------------------------------------------------------------
def to_dot(diagram: ERDiagram) -> str:
    lines = [
        "digraph er {",
        '  graph [rankdir=LR, bgcolor="#f8fafc", fontname="Helvetica", '
        f'label="{_dot_escape(diagram.title)}", labelloc=t];',
        '  node [shape=record, fontname="Helvetica", fontsize=10];',
        '  edge [fontname="Helvetica", fontsize=9, color="#64748b"];',
    ]
    for node in diagram.nodes:
        lines.append(f'  "{_dot_escape(node.key)}" [label="{_dot_record(node)}"];')
    for edge in diagram.edges:
        style = ", style=dashed" if edge.weak else ""
        label = f"{edge.card_a}:{edge.card_b} {edge.label}"
        lines.append(
            f'  "{_dot_escape(edge.a)}" -> "{_dot_escape(edge.b)}" '
            f'[label="{_dot_escape(label)}"{style}];'
        )
    lines.append("}")
    return "\n".join(lines) + "\n"


def _dot_record(node: ERNode) -> str:
    rows = [f"{_dot_escape(node.name)}"]
    for attr in node.attributes[:MAX_ROWS]:
        label = str(attr.get("label") or attr.get("key") or "")
        prefix = "PK " if attr.get("pk") else ""
        if attr.get("multivalued"):
            prefix = (prefix + "MV ").strip() + " "
        rows.append(f"{prefix}{_dot_escape(label)}")
    if len(node.attributes) > MAX_ROWS:
        rows.append(f"+{len(node.attributes) - MAX_ROWS} mas")
    body = "\\l".join(rows)
    if body:
        body += "\\l"
    return "{" + body + "}"


def _dot_escape(text: str) -> str:
    return (text or "").replace("\\", "\\\\").replace('"', '\\"')


# ---------------------------------------------------------------------------
# Dia
# ---------------------------------------------------------------------------
def to_dia(diagram: ERDiagram) -> bytes:
    xml = _dia_xml(diagram)
    return gzip.compress(xml.encode("utf-8"), mtime=0)


def _dia_xml(diagram: ERDiagram) -> str:
    counter = {"value": 0}

    def nid() -> str:
        value = counter["value"]
        counter["value"] += 1
        return f"O{value}"

    lines: List[str] = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        f'<dia:diagram xmlns:dia="{DIA_NS}">',
        "  <dia:diagramdata>",
        '    <dia:attribute name="background"><dia:color val="#f8fafc"/></dia:attribute>',
        '    <dia:attribute name="paper"><dia:composite type="paper">',
        '      <dia:attribute name="name"><dia:string>#A4#</dia:string></dia:attribute>',
        '      <dia:attribute name="tmargin"><dia:real val="2.8222"/></dia:attribute>',
        '      <dia:attribute name="bmargin"><dia:real val="2.8222"/></dia:attribute>',
        '      <dia:attribute name="lmargin"><dia:real val="2.8222"/></dia:attribute>',
        '      <dia:attribute name="rmargin"><dia:real val="2.8222"/></dia:attribute>',
        '      <dia:attribute name="is_portrait"><dia:boolean val="true"/></dia:attribute>',
        '      <dia:attribute name="scaling"><dia:real val="1"/></dia:attribute>',
        '      <dia:attribute name="fitto"><dia:boolean val="false"/></dia:attribute>',
        "    </dia:composite></dia:attribute>",
        '    <dia:attribute name="grid"><dia:composite type="grid">',
        '      <dia:attribute name="width_x"><dia:real val="0.5"/></dia:attribute>',
        '      <dia:attribute name="width_y"><dia:real val="0.5"/></dia:attribute>',
        '      <dia:attribute name="visible_x"><dia:int val="1"/></dia:attribute>',
        '      <dia:attribute name="visible_y"><dia:int val="1"/></dia:attribute>',
        "    </dia:composite></dia:attribute>",
        '    <dia:attribute name="guides"><dia:composite type="guides">'
        '<dia:attribute name="hguides"/><dia:attribute name="vguides"/>'
        "</dia:composite></dia:attribute>",
        "  </dia:diagramdata>",
        '  <dia:layer name="Background" visible="true">',
    ]

    for node in diagram.nodes:
        lines.extend(_dia_box(node, nid))

    for edge in diagram.edges:
        if len(edge.points) < 2:
            continue
        lines.extend(_dia_line(edge, nid))
        if edge.cardinality == "M:N":
            lines.extend(_dia_diamond(edge, nid))
        else:
            lines.extend(
                _dia_text(edge.label_x, edge.label_y, _edge_label(edge), nid, size=0.4)
            )

    lines.extend(
        [
            "  </dia:layer>",
            "</dia:diagram>",
        ]
    )
    return "\n".join(lines) + "\n"


def _dia_box(node: ERNode, nid) -> List[str]:
    x = _cm(node.x)
    y = _cm(node.y)
    x2 = _cm(node.x + node.width)
    y2 = _cm(node.y + node.height)
    w = _cm(node.width)
    h = _cm(node.height)
    fill = "#fef3c7" if node.weak else "#ffffff"
    lines = [
        f'    <dia:object type="Standard - Box" version="0" id="{nid()}">',
        f'      <dia:attribute name="obj_pos"><dia:point val="{x},{y}"/></dia:attribute>',
        f'      <dia:attribute name="obj_bb"><dia:rectangle val="{x},{y};{x2},{y2}"/></dia:attribute>',
        f'      <dia:attribute name="elem_corner"><dia:point val="{x},{y}"/></dia:attribute>',
        f'      <dia:attribute name="elem_width"><dia:real val="{w}"/></dia:attribute>',
        f'      <dia:attribute name="elem_height"><dia:real val="{h}"/></dia:attribute>',
        '      <dia:attribute name="border_width"><dia:real val="0.08"/></dia:attribute>',
        '      <dia:attribute name="border_color"><dia:color val="#334155"/></dia:attribute>',
        f'      <dia:attribute name="inner_color"><dia:color val="{fill}"/></dia:attribute>',
        '      <dia:attribute name="show_background"><dia:boolean val="true"/></dia:attribute>',
        '      <dia:attribute name="corner_radius"><dia:real val="0.10"/></dia:attribute>',
        "    </dia:object>",
    ]
    lines.extend(
        _dia_text(
            node.x + 10,
            node.y + 8,
            _truncate(node.name, 34),
            nid,
            size=0.5,
            align="left",
            color="#0f172a",
        )
    )
    shown = node.attributes[:MAX_ROWS]
    for index, attr in enumerate(shown):
        label = str(attr.get("label") or attr.get("key") or "")
        prefix = "PK " if attr.get("pk") else ""
        if attr.get("multivalued"):
            prefix = (prefix + "MV ").strip() + " "
        lines.extend(
            _dia_text(
                node.x + 12,
                node.y + 44 + index * 22,
                _truncate(f"{prefix}{label}", 34),
                nid,
                size=0.32,
                align="left",
            )
        )
    if len(node.attributes) > MAX_ROWS:
        lines.extend(
            _dia_text(
                node.x + 12,
                node.y + 44 + MAX_ROWS * 22,
                f"+{len(node.attributes) - MAX_ROWS} atributo(s) mas",
                nid,
                size=0.3,
                align="left",
            )
        )
    return lines


def _dia_line(edge: EREdge, nid) -> List[str]:
    (x1, y1), (x2, y2) = edge.points[0], edge.points[-1]
    min_x = min(x1, x2)
    min_y = min(y1, y2)
    max_x = max(x1, x2)
    max_y = max(y1, y2)
    return [
        f'    <dia:object type="Standard - Line" version="0" id="{nid()}">',
        f'      <dia:attribute name="obj_pos"><dia:point val="{_cm(x1)},{_cm(y1)}"/></dia:attribute>',
        f'      <dia:attribute name="obj_bb"><dia:rectangle val="{_cm(min_x)},{_cm(min_y)};'
        f'{_cm(max_x)},{_cm(max_y)}"/></dia:attribute>',
        '      <dia:attribute name="conn_endpoints">',
        f'        <dia:point val="{_cm(x1)},{_cm(y1)}"/>',
        f'        <dia:point val="{_cm(x2)},{_cm(y2)}"/>',
        "      </dia:attribute>",
        '      <dia:attribute name="numcp"><dia:int val="1"/></dia:attribute>',
        '      <dia:attribute name="line_width"><dia:real val="0.05"/></dia:attribute>',
        '      <dia:attribute name="line_color"><dia:color val="#64748b"/></dia:attribute>',
        "    </dia:object>",
    ]


def _dia_diamond(edge: EREdge, nid) -> List[str]:
    cx = edge.label_x
    cy = edge.label_y
    size = 34.0
    points = [
        (cx, cy - size),
        (cx + size, cy),
        (cx, cy + size),
        (cx - size, cy),
    ]
    poly_points = "".join(
        f'<dia:point val="{_cm(px)},{_cm(py)}"/>' for px, py in points
    )
    min_x = min(px for px, _ in points)
    min_y = min(py for _, py in points)
    max_x = max(px for px, _ in points)
    max_y = max(py for _, py in points)
    lines = [
        f'    <dia:object type="Standard - Polygon" version="0" id="{nid()}">',
        f'      <dia:attribute name="obj_pos"><dia:point val="{_cm(cx)},{_cm(cy - size)}"/>'
        "</dia:attribute>",
        f'      <dia:attribute name="obj_bb"><dia:rectangle val="{_cm(min_x)},{_cm(min_y)};'
        f'{_cm(max_x)},{_cm(max_y)}"/></dia:attribute>',
        f'      <dia:attribute name="poly_points">{poly_points}</dia:attribute>',
        '      <dia:attribute name="border_width"><dia:real val="0.05"/></dia:attribute>',
        '      <dia:attribute name="border_color"><dia:color val="#64748b"/></dia:attribute>',
        '      <dia:attribute name="inner_color"><dia:color val="#ffffff"/></dia:attribute>',
        '      <dia:attribute name="show_background"><dia:boolean val="true"/></dia:attribute>',
        "    </dia:object>",
    ]
    lines.extend(_dia_text(cx, cy + size + 10, edge.label, nid, size=0.3))
    return lines


def _dia_text(
    x: float,
    y: float,
    text: str,
    nid,
    size: float = 0.35,
    align: str = "center",
    color: str = "#334155",
) -> List[str]:
    cm_x = _cm(x)
    cm_y = _cm(y)
    anchor = {"left": 0, "center": 1, "right": 2}.get(align, 1)
    return [
        f'    <dia:object type="Standard - Text" version="1" id="{nid()}">',
        f'      <dia:attribute name="obj_pos"><dia:point val="{cm_x},{cm_y}"/></dia:attribute>',
        f'      <dia:attribute name="obj_bb"><dia:rectangle val="{cm_x},{_cm(y - 6)};'
        f'{_cm(x + 180)},{_cm(y + 22)}"/></dia:attribute>',
        '      <dia:attribute name="text"><dia:composite type="text">',
        f'        <dia:attribute name="string"><dia:string>#{escape(text)}#</dia:string>'
        "</dia:attribute>",
        '        <dia:attribute name="font"><dia:font family="sans" style="0" '
        'name="Helvetica"/></dia:attribute>',
        f'        <dia:attribute name="height"><dia:real val="{size}"/></dia:attribute>',
        f'        <dia:attribute name="pos"><dia:point val="{cm_x},{cm_y}"/></dia:attribute>',
        f'        <dia:attribute name="color"><dia:color val="{color}"/></dia:attribute>',
        f'        <dia:attribute name="alignment"><dia:enum val="{anchor}"/></dia:attribute>',
        "      </dia:composite></dia:attribute>",
        '      <dia:attribute name="valign"><dia:enum val="3"/></dia:attribute>',
        "    </dia:object>",
    ]


def _cm(value: float) -> str:
    return f"{value * CM:.4f}"


def _edge_label(edge: EREdge) -> str:
    return f"{edge.card_a}:{edge.card_b} {edge.label}"


def _truncate(text: str, limit: int) -> str:
    text = text or ""
    return text if len(text) <= limit else text[: limit - 3] + "..."
