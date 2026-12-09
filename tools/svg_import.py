"""SVG artwork → Flank drawings (format/symbol-object.md, "A drawing").

    from svg_import import svg_drawings
    drawings = svg_drawings(Path('cutie.svg'), height=40)   # [(name, drawing), ...] back to front

Each <path> becomes one drawing, so shapes stack like the SVG's own
(a keyhole on a gold heart stays black instead of mixing). Flash edges
only have quadratic curves: cubic curves and arcs are split into short
quadratics that follow them closely. Coordinates come out in twips,
centered on the artwork's middle, scaled so the artwork is `height`
pixels tall.

Reads what plain hand-written or exported SVG uses: path commands
M L H V C S Q T A Z (absolute and relative), fill, stroke, stroke-width,
stroke-linecap, fill/stroke inherited from <svg> or <g>. Not transforms,
CSS, gradients or other elements (rect, circle…): convert those to paths
first.
"""
import math
import re
import xml.etree.ElementTree as ET
from pathlib import Path

SVG = '{http://www.w3.org/2000/svg}'
NUMBER = r'[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?'
TOKEN = re.compile(rf'[MmLlHhVvCcSsQqTtAaZz]|{NUMBER}')
COUNTS = {'M': 2, 'L': 2, 'H': 1, 'V': 1, 'C': 6, 'S': 4, 'Q': 4, 'T': 2, 'A': 7, 'Z': 0}


def parse_path(d):
    """Path data → subpaths, each [start, [('L', p) | ('Q', c, p) | ('C', c1, c2, p)], closed]."""
    tokens = TOKEN.findall(d)
    subpaths, pos, start, i, command = [], (0.0, 0.0), (0.0, 0.0), 0, None
    last_control, current = None, None

    while i < len(tokens):
        if tokens[i].isalpha():
            command = tokens[i]
            i += 1
            if command in 'Zz':
                if current:
                    current[2] = True
                    if pos != start:
                        current[1].append(('L', start))
                pos, last_control, current = start, None, None
                continue
        upper, relative = command.upper(), command.islower()
        values = [float(v) for v in tokens[i:i + COUNTS[upper]]]
        i += COUNTS[upper]
        ox, oy = pos if relative else (0.0, 0.0)

        def at(k):
            return values[k] + ox, values[k + 1] + oy

        if upper == 'M':
            pos = start = at(0)
            current = [start, [], False]
            subpaths.append(current)
            command = 'l' if relative else 'L'      # numbers after a move are lines
            last_control = None
            continue
        if current is None:                           # drawing after Z continues from the start
            current = [pos, [], False]
            subpaths.append(current)
        if upper == 'L':
            pos = at(0)
            current[1].append(('L', pos))
            last_control = None
        elif upper == 'H':
            pos = (values[0] + ox, pos[1])
            current[1].append(('L', pos))
            last_control = None
        elif upper == 'V':
            pos = (pos[0], values[0] + oy)
            current[1].append(('L', pos))
            last_control = None
        elif upper == 'C':
            c1, c2, end = at(0), at(2), at(4)
            current[1].append(('C', c1, c2, end))
            pos, last_control = end, ('C', c2)
        elif upper == 'S':
            c1 = reflect(pos, last_control, 'C')
            c2, end = at(0), at(2)
            current[1].append(('C', c1, c2, end))
            pos, last_control = end, ('C', c2)
        elif upper == 'Q':
            c, end = at(0), at(2)
            current[1].append(('Q', c, end))
            pos, last_control = end, ('Q', c)
        elif upper == 'T':
            c, end = reflect(pos, last_control, 'Q'), at(0)
            current[1].append(('Q', c, end))
            pos, last_control = end, ('Q', c)
        elif upper == 'A':
            end = at(5)
            for c1, c2, p in arc_cubics(pos, values[0], values[1], values[2], values[3], values[4], end):
                current[1].append(('C', c1, c2, p))
            pos, last_control = end, None
    return subpaths


def reflect(pos, last_control, kind):
    if last_control and last_control[0] == kind:
        cx, cy = last_control[1]
        return 2 * pos[0] - cx, 2 * pos[1] - cy
    return pos


def arc_cubics(p0, rx, ry, angle, large, sweep, p1):
    """An SVG arc → cubic Béziers (the SVG spec's endpoint-to-center conversion)."""
    if p0 == p1:
        return []
    if rx == 0 or ry == 0:
        return [(p0, p1, p1)]
    rx, ry, phi = abs(rx), abs(ry), math.radians(angle)
    cos, sin = math.cos(phi), math.sin(phi)
    dx, dy = (p0[0] - p1[0]) / 2, (p0[1] - p1[1]) / 2
    x1, y1 = cos * dx + sin * dy, -sin * dx + cos * dy
    scale = x1 * x1 / (rx * rx) + y1 * y1 / (ry * ry)
    if scale > 1:
        rx, ry = rx * math.sqrt(scale), ry * math.sqrt(scale)
    num = rx * rx * ry * ry - rx * rx * y1 * y1 - ry * ry * x1 * x1
    factor = math.sqrt(max(0.0, num / (rx * rx * y1 * y1 + ry * ry * x1 * x1)))
    if large == sweep:
        factor = -factor
    cx1, cy1 = factor * rx * y1 / ry, -factor * ry * x1 / rx
    cx = cos * cx1 - sin * cy1 + (p0[0] + p1[0]) / 2
    cy = sin * cx1 + cos * cy1 + (p0[1] + p1[1]) / 2

    def angle_of(ux, uy):
        return math.atan2(uy, ux)
    theta = angle_of((x1 - cx1) / rx, (y1 - cy1) / ry)
    delta = angle_of((-x1 - cx1) / rx, (-y1 - cy1) / ry) - theta
    if sweep and delta < 0:
        delta += 2 * math.pi
    elif not sweep and delta > 0:
        delta -= 2 * math.pi
    pieces = max(1, math.ceil(abs(delta) / (math.pi / 2)))
    step = delta / pieces
    k = 4 / 3 * math.tan(step / 4)

    def point(t):
        x, y = rx * math.cos(t), ry * math.sin(t)
        return cos * x - sin * y + cx, sin * x + cos * y + cy

    def tangent(t):
        x, y = -rx * math.sin(t), ry * math.cos(t)
        return cos * x - sin * y, sin * x + cos * y
    out = []
    for n in range(pieces):
        a, b = theta + n * step, theta + (n + 1) * step
        pa, pb, ta, tb = point(a), point(b), tangent(a), tangent(b)
        out.append(((pa[0] + k * ta[0], pa[1] + k * ta[1]), (pb[0] - k * tb[0], pb[1] - k * tb[1]),
                    p1 if n == pieces - 1 else pb))
    return out


def cubic_to_quads(p0, c1, c2, p3, pieces=4):
    """A cubic Bézier → quadratics: split into `pieces`, each matched at its ends."""
    def at(t):
        u = 1 - t
        return tuple(u ** 3 * a + 3 * u * u * t * b + 3 * u * t * t * c + t ** 3 * d
                     for a, b, c, d in zip(p0, c1, c2, p3))

    def slope(t):
        u = 1 - t
        return tuple(3 * u * u * (b - a) + 6 * u * t * (c - b) + 3 * t * t * (d - c)
                     for a, b, c, d in zip(p0, c1, c2, p3))
    out = []
    for n in range(pieces):
        t0, t1 = n / pieces, (n + 1) / pieces
        a, b = at(t0), at(t1)
        da, db = slope(t0), slope(t1)
        # The quadratic's control point: where the end tangents meet; midpoint if parallel.
        cross = da[0] * db[1] - da[1] * db[0]
        if abs(cross) < 1e-9:
            control = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
        else:
            s = ((b[0] - a[0]) * db[1] - (b[1] - a[1]) * db[0]) / cross
            control = (a[0] + s * da[0], a[1] + s * da[1])
            # A wild meeting point (an inflection) falls back to the midpoint rule.
            if math.dist(control, a) > 4 * math.dist(a, b) + 1e-9:
                mid = at((t0 + t1) / 2)
                control = (2 * mid[0] - (a[0] + b[0]) / 2, 2 * mid[1] - (a[1] + b[1]) / 2)
        out.append((control, b))
    return out


def style_of(element, inherited):
    style = dict(inherited)
    for name in ('fill', 'stroke', 'stroke-width', 'stroke-linecap'):
        if element.get(name) is not None:
            style[name] = element.get(name)
    return style


def color(value):
    value = value.strip()
    if re.fullmatch(r'#[0-9a-fA-F]{3}', value):
        value = '#' + ''.join(ch * 2 for ch in value[1:])
    if not re.fullmatch(r'#[0-9a-fA-F]{6}', value):
        raise ValueError(f'unsupported SVG color {value!r}: use #rrggbb')
    return value.upper()


def svg_drawings(path, height):
    """[(name, drawing)] back to front, centered, `height` pixels tall."""
    root = ET.parse(path).getroot()
    viewbox = [float(v) for v in root.get('viewBox', '').replace(',', ' ').split()]
    if len(viewbox) != 4:
        raise ValueError(f'{path}: needs a viewBox')
    vx, vy, vw, vh = viewbox
    scale = height / vh
    cx, cy = vx + vw / 2, vy + vh / 2

    def twips(p):
        return f'{round((p[0] - cx) * scale * 20, 2):g} {round((p[1] - cy) * scale * 20, 2):g}'

    found = []

    def walk(element, inherited):
        style = style_of(element, inherited)
        if element.tag == SVG + 'path':
            found.append((element, style))
        for child in element:
            walk(child, style)
    walk(root, {'fill': '#000000'})

    drawings = []
    for number, (element, style) in enumerate(found, 1):
        fill = style.get('fill', '#000000')
        stroke = style.get('stroke', 'none')
        drawing = {'fills': {}, 'strokes': {}, 'edges': []}
        fill_id = stroke_id = 0
        if fill != 'none':
            drawing['fills']['1'] = {'color': color(fill)}
            fill_id = 1
        if stroke != 'none':
            caps = {'butt': 'none', 'square': 'square'}.get(style.get('stroke-linecap'), 'round')
            drawing['strokes']['1'] = {'color': color(stroke),
                                       'weight': round(float(style.get('stroke-width', 1)) * scale, 3),
                                       'caps': caps}
            stroke_id = 1
        for start, steps, closed in parse_path(element.get('d', '')):
            if not steps:
                continue
            text, pos = ['!' + twips(start)], start
            for step in steps:
                if step[0] == 'L':
                    text.append('|' + twips(step[1]))
                    pos = step[1]
                elif step[0] == 'Q':
                    text.append(f'[{twips(step[1])} {twips(step[2])}')
                    pos = step[2]
                else:
                    for control, end in cubic_to_quads(pos, step[1], step[2], step[3]):
                        text.append(f'[{twips(control)} {twips(end)}')
                    pos = step[3]
            # An open path can't hold a fill on its own: close it for the fill only.
            if fill_id and not closed and pos != start:
                drawing['edges'].append([fill_id, 0, 0, '!' + twips(pos) + '|' + twips(start)])
            drawing['edges'].append([fill_id, 0, stroke_id, ''.join(text)])
        title = element.get('id') or f'path {number}'
        drawings.append((title, drawing))
    return drawings
