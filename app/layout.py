"""Distribucion automatica de nodos para el diagrama E-R.

El algoritmo es deliberadamente simple: una cuadricula con separacion uniforme.
No requiere Graphviz ni ninguna libreria externa y produce posiciones estables
para que el mismo requerimiento genere el mismo diagrama.
"""

from __future__ import annotations

import math
from typing import List, Optional

from .er import ERDiagram, EREdge, ERNode

NODE_WIDTH = 240.0
HEADER_HEIGHT = 36.0
ROW_HEIGHT = 22.0
PADDING = 10.0
MAX_ROWS = 14
MARGIN = 70.0
GAP_X = 90.0
GAP_Y = 70.0


def layout_er(diagram: ERDiagram, max_columns: Optional[int] = None) -> ERDiagram:
    count = len(diagram.nodes)
    if count == 0:
        diagram.width = 640.0
        diagram.height = 240.0
        return diagram

    columns = max_columns or max(1, math.ceil(math.sqrt(count)))
    columns = max(1, min(columns, count))
    rows = math.ceil(count / columns)

    for node in diagram.nodes:
        node.width = NODE_WIDTH
        node.height = _node_height(node)

    row_heights = [0.0] * rows
    for index, node in enumerate(diagram.nodes):
        row = index // columns
        row_heights[row] = max(row_heights[row], node.height)

    x = MARGIN
    y = MARGIN
    for index, node in enumerate(diagram.nodes):
        row = index // columns
        column = index % columns
        if column == 0 and index > 0:
            y += row_heights[row - 1] + GAP_Y
            x = MARGIN
        node.x = x
        node.y = y
        x += node.width + GAP_X

    content_width = columns * NODE_WIDTH + (columns - 1) * GAP_X
    content_height = sum(row_heights) + (rows - 1) * GAP_Y
    diagram.width = content_width + 2 * MARGIN
    diagram.height = content_height + 2 * MARGIN

    _layout_edges(diagram)
    return diagram


def _node_height(node: ERNode) -> float:
    rows = min(len(node.attributes), MAX_ROWS)
    if len(node.attributes) > MAX_ROWS:
        rows += 1
    rows = max(rows, 1)
    return HEADER_HEIGHT + rows * ROW_HEIGHT + PADDING * 2


def _layout_edges(diagram: ERDiagram) -> None:
    by_key = {node.key: node for node in diagram.nodes}
    counters: dict = {}
    for edge in diagram.edges:
        a = by_key.get(edge.a)
        b = by_key.get(edge.b)
        if a is None or b is None:
            continue
        start = _border_point(a, b)
        end = _border_point(b, a)
        edge.points = [start, end]
        key = tuple(sorted((edge.a, edge.b)))
        index = counters.get(key, 0)
        counters[key] = index + 1
        edge.label_x = (start[0] + end[0]) / 2
        edge.label_y = (start[1] + end[1]) / 2 - 6 - index * 14


def _border_point(source: ERNode, target: ERNode) -> tuple:
    cx = source.x + source.width / 2
    cy = source.y + source.height / 2
    tx = target.x + target.width / 2
    ty = target.y + target.height / 2
    dx = tx - cx
    dy = ty - cy
    if dx == 0 and dy == 0:
        return (cx, cy)
    half_w = source.width / 2
    half_h = source.height / 2
    scale_x = abs(half_w / dx) if dx else float("inf")
    scale_y = abs(half_h / dy) if dy else float("inf")
    scale = min(scale_x, scale_y)
    return (round(cx + dx * scale, 2), round(cy + dy * scale, 2))


def canvas(diagram: ERDiagram, padding: float = 20.0) -> tuple:
    return (diagram.width + padding * 2, diagram.height + padding * 2)


def edge_label(edge: EREdge) -> str:
    return f"{edge.card_a}:{edge.card_b} {edge.label}"
