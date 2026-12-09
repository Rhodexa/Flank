"""Symbol object → PNG, drawn straight from the edges.

  python3 render/raster.py OBJECT_FOLDER OUT.png [--frame N] [--symbol NAME] [--height 800]

No closed shapes and no SVG: every fill gathers the edges that have it on
one side, and each pixel gets the exact share of its area that each fill
covers. Within one drawing those shares are *added* (Flash's way), so two
colors meeting along an edge always fill the pixel 100%: no seams. Between
separate drawings, pictures stack normally (front over back).

Coverage comes from signed-area accumulation (the technique of font
rasterizers such as font-rs): each edge adds its signed area to the cells
it crosses, and a running sum along each row gives how much of every pixel
is inside. Edges don't have to be chained into loops for this.

Speed (2026-12-09): a shot frame of MLP924_026 at 400 px takes ~1.5 s,
down from ~7 s. Edge strings are read once per document, the picture's box
is measured directly instead of building an SVG, and the area accumulation
runs on all edges at once (NumPy). Curve sampling is now the largest cost.
"""
import argparse
import json
import math
from pathlib import Path

import numpy as np
from PIL import Image

from render import (IDENTITY, NO_COLOR, apply_color, compose, compose_color,
                    Renderer as SvgRenderer, reverse, segments)
from document import load
from brush import bend, strokes as join_strokes
from timing import child_frame, drawing_at, place


# ── geometry ────────────────────────────────────────────────────────────────

def transform(matrix, x, y):
    a, b, c, d, tx, ty = matrix
    return a * x + c * y + tx, b * x + d * y + ty


def flatten(seg, matrix, tolerance=0.15):
    """A segment (move, lines, curves) → list of points in pixels."""
    points = [transform(matrix, *seg[0][1:])]
    for command in seg[1:]:
        if command[0] == 'L':
            points.append(transform(matrix, *command[1:]))
            continue
        (x0, y0), (cx, cy), (x1, y1) = points[-1], transform(matrix, *command[1:3]), transform(matrix, *command[3:5])
        # How far the curve bends away from a straight line decides how many steps it needs.
        bend = math.hypot(x0 - 2 * cx + x1, y0 - 2 * cy + y1)
        steps = max(1, math.ceil(math.sqrt(bend / (4 * tolerance))))
        for i in range(1, steps + 1):
            t = i / steps
            u = 1 - t
            points.append((u * u * x0 + 2 * u * t * cx + t * t * x1,
                           u * u * y0 + 2 * u * t * cy + t * t * y1))
    return points


def accumulate(area, lines):
    """Add each line's signed area to the cells it crosses (font-rs's method),
    all lines at once.

    `area` is (rows, columns + 2); `lines` is an (n, 4) array of x0, y0, x1,
    y1 in the array's own pixel coordinates, all inside it. Each line is cut
    at pixel rows; within a row it covers one column, or a run of them.
    """
    lines = np.asarray(lines, dtype=float).reshape(-1, 4)
    lines = lines[np.abs(lines[:, 1] - lines[:, 3]) >= 1e-9]
    if not len(lines):
        return
    down = lines[:, 1] > lines[:, 3]
    x0 = np.where(down, lines[:, 2], lines[:, 0])
    y0 = np.where(down, lines[:, 3], lines[:, 1])
    x1 = np.where(down, lines[:, 0], lines[:, 2])
    y1 = np.where(down, lines[:, 1], lines[:, 3])
    direction = np.where(down, -1.0, 1.0)
    slope = (x1 - x0) / (y1 - y0)

    # One entry per (line, row it crosses).
    first = np.floor(y0).astype(np.int64)
    last = np.minimum(area.shape[0], np.ceil(y1).astype(np.int64))
    count = np.maximum(last - first, 0)
    which = np.repeat(np.arange(len(lines)), count)
    row = first[which] + (np.arange(count.sum()) - np.repeat(np.cumsum(count) - count, count))
    top = np.maximum(row, y0[which])
    dy = np.minimum(row + 1, y1[which]) - top
    x = x0[which] + slope[which] * (top - y0[which])
    x_next = x + slope[which] * dy
    d = dy * direction[which]

    left, right = np.minimum(x, x_next), np.maximum(x, x_next)
    left_floor = np.floor(left)
    left_i = left_floor.astype(np.int64)
    right_i = np.ceil(right).astype(np.int64)
    width = area.shape[1]
    flat = area.reshape(-1)
    base = row * width

    def add(columns, values):
        np.add.at(flat, base_sel + columns, values)

    one = right_i <= left_i + 1                    # stays inside one pixel column
    base_sel = base[one]
    middle = 0.5 * (x[one] + x_next[one]) - left_floor[one]
    add(left_i[one], d[one] - d[one] * middle)
    add(left_i[one] + 1, d[one] * middle)

    many = ~one                                    # crosses several columns
    if many.any():
        base_sel = base[many]
        l, r, li, ri, dm = left[many], right[many], left_i[many], right_i[many], d[many]
        s = 1.0 / (r - l)
        left_frac = l - left_floor[many]
        a0 = 0.5 * s * (1 - left_frac) ** 2
        right_frac = r - ri + 1
        am = 0.5 * s * right_frac ** 2
        add(li, dm * a0)
        add(ri, dm * am)
        two = ri == li + 2
        a1 = s * (1.5 - left_frac)
        a2 = a1 + (ri - li - 3) * s
        add(li + 1, np.where(two, dm * (1 - a0 - am), dm * (a1 - a0)))
        add(ri - 1, np.where(two, 0.0, dm * (1 - a2 - am)))
        # The run in between, columns li + 2 … ri - 2, each gets d·s: added as
        # a step up and a step down, summed along the row afterwards.
        run = ~two
        if run.any():
            steps = np.zeros_like(area)
            step_flat = steps.reshape(-1)
            np.add.at(step_flat, base_sel[run] + li[run] + 2, dm[run] * s[run])
            np.add.at(step_flat, base_sel[run] + ri[run] - 1, -dm[run] * s[run])
            area += np.cumsum(steps, axis=1)


def polyline_lines(polylines, left, top):
    """Polylines → an (n, 4) array of their line pieces, shifted by (left, top)."""
    sizes = np.fromiter((len(points) for points in polylines), dtype=np.int64, count=len(polylines))
    if sizes.sum() < 2:
        return np.zeros((0, 4))
    p = np.array([q for points in polylines for q in points], dtype=float).reshape(-1, 2)
    p -= (left, top)
    # A piece joins point i to i + 1, unless i is the last point of its polyline.
    last = np.cumsum(sizes) - 1
    keep = np.ones(len(p) - 1, dtype=bool)
    keep[last[:-1][last[:-1] < len(keep)]] = False
    return np.hstack([p[:-1], p[1:]])[keep]


def coverage(polylines, box):
    """How much of each pixel in `box` the closed edge set covers (0..1)."""
    left, top, width, height = box
    area = np.zeros((height, width + 2))
    accumulate(area, polyline_lines(polylines, left, top))
    return np.clip(np.abs(np.cumsum(area, axis=1)[:, :width]), 0, 1)


def stroke_outline(points, half_width):
    """A stroke as small shapes (one quad per step, a disc at each joint), all turning the same way."""
    shapes = []
    disc = [(math.cos(k * math.pi / 8), math.sin(k * math.pi / 8)) for k in range(17)]
    for (xa, ya), (xb, yb) in zip(points, points[1:]):
        length = math.hypot(xb - xa, yb - ya)
        if length < 1e-9:
            continue
        nx, ny = -(yb - ya) / length * half_width, (xb - xa) / length * half_width
        quad = [(xa + nx, ya + ny), (xb + nx, yb + ny), (xb - nx, yb - ny), (xa - nx, ya - ny)]
        if signed_area(quad) < 0:
            quad.reverse()
        shapes.append(quad + [quad[0]])
    for x, y in points:                            # round joins and caps
        shapes.append([(x + half_width * cx, y + half_width * cy) for cx, cy in disc])
    return shapes


def signed_area(points):
    return 0.5 * sum(xa * yb - xb * ya for (xa, ya), (xb, yb) in zip(points, points[1:] + points[:1]))


# ── paint ───────────────────────────────────────────────────────────────────

def hex_rgb(color):
    return np.array([int(color[i:i + 2], 16) for i in (1, 3, 5)], dtype=float) / 255


def gradient_colors(style, color_transform, to_pixels, box):
    """Per-pixel premultiplied color and alpha of a gradient fill inside `box`."""
    kind = 'linear' if 'linear' in style else 'radial'
    g = style[kind]
    a, b, c, d, tx, ty = compose(to_pixels, tuple(g['matrix']))
    det = a * d - b * c or 1e-12
    left, top, width, height = box
    xs, ys = np.meshgrid(np.arange(width) + left + 0.5, np.arange(height) + top + 0.5)
    # Back from pixels into the gradient's own space.
    gx = (d * (xs - tx) - c * (ys - ty)) / det
    gy = (-b * (xs - tx) + a * (ys - ty)) / det
    t = (gx + 819.2) / 1638.4 if kind == 'linear' else np.hypot(gx, gy) / 819.2
    t = np.clip(t, 0, 1)
    ratios = [stop[0] for stop in g['stops']]
    painted = [apply_color(stop[1], stop[2], color_transform) for stop in g['stops']]
    alpha = np.interp(t, ratios, [p[1] for p in painted])
    rgb = np.stack([np.interp(t, ratios, [hex_rgb(p[0])[k] for p in painted]) for k in range(3)], axis=-1)
    return rgb * alpha[..., None], alpha


# ── pictures ────────────────────────────────────────────────────────────────

class Picture:
    """A premultiplied RGBA canvas; front things go `over` back things."""

    def __init__(self, width, height):
        self.pixels = np.zeros((height, width, 4))

    def put(self, layer, box):
        """Lay a (h, w, 4) premultiplied layer over this picture at `box`, cropping to the canvas."""
        left, top, width, height = box
        H, W = self.pixels.shape[:2]
        x0, y0, x1, y1 = max(left, 0), max(top, 0), min(left + width, W), min(top + height, H)
        if x0 >= x1 or y0 >= y1:
            return
        src = layer[y0 - top:y1 - top, x0 - left:x1 - left]
        dst = self.pixels[y0:y1, x0:x1]
        dst *= 1 - src[..., 3:4]
        dst += src


class Rasterizer:
    def __init__(self, doc, view, width, height):
        self.doc = doc
        self.view = view                       # world → pixels
        self.width, self.height = width, height

    def drawing(self, d, color_transform, world, target, white):
        to_pixels = compose(self.view, world)
        fills, strokes, brushed, every_point = {}, {}, {}, []
        brushes = self.doc.get('brushes', {})
        for left_fill, right_fill, stroke, path in d['edges']:
            for seg in segments(path):
                if left_fill:
                    fills.setdefault(left_fill, []).append(flatten(seg, to_pixels))
                if right_fill:
                    fills.setdefault(right_fill, []).append(flatten(reverse(seg), to_pixels))
                if stroke and d['strokes'].get(str(stroke), {}).get('brush') in brushes:
                    brushed.setdefault(stroke, []).append(flatten(seg, IDENTITY))   # bent in the drawing's own space
                elif stroke:
                    strokes.setdefault(stroke, []).append(flatten(seg, to_pixels))
        scale = math.sqrt(abs(to_pixels[0] * to_pixels[3] - to_pixels[1] * to_pixels[2]))
        stroke_shapes = {}
        for stroke, lines in strokes.items():
            style = d['strokes'].get(str(stroke), {})
            half = max(style.get('weight', 1) * scale / 2, 0.5)
            stroke_shapes[stroke] = [shape for points in lines for shape in stroke_outline(points, half)]
        # An art brush's stroke is its artwork bent along the line: [(art drawing, outlines in pixels)].
        brush_art = []
        for stroke, pieces in brushed.items():
            style = d['strokes'][str(stroke)]
            brush = brushes[style['brush']]
            for whole in join_strokes(pieces):
                for art_id in brush['art']:
                    art = self.doc['drawings'][art_id]
                    outlines = [flatten(seg if left else reverse(seg), IDENTITY)
                                for left, right, _, path in art['edges'] for seg in segments(path)]
                    bent = bend(outlines, brush, style.get('weight', brush['size']), whole)
                    brush_art.append((art, [[transform(to_pixels, x, y) for x, y in outline] for outline in bent]))
        for polylines in list(fills.values()) + list(stroke_shapes.values()) + [o for _, o in brush_art]:
            for points in polylines:
                every_point.extend(points)
        if not every_point:
            return
        xs = [p[0] for p in every_point]
        ys = [p[1] for p in every_point]
        left, top = math.floor(min(xs)) - 1, math.floor(min(ys)) - 1
        box = (left, top, math.ceil(max(xs)) - left + 2, math.ceil(max(ys)) - top + 2)
        if box[2] * box[3] > 4e7:
            return                              # absurdly large: skip rather than run out of memory

        # Fills of one drawing are added, not stacked: shared edges can't leak.
        layer = np.zeros((box[3], box[2], 4))
        for fill, polylines in fills.items():
            cover = coverage(polylines, box)
            style = d['fills'].get(str(fill), {'color': '#000000'})
            if white:
                layer += cover[..., None]
                continue
            if 'color' in style:
                color, alpha = apply_color(style['color'], style.get('alpha', 1), color_transform)
                layer[..., :3] += cover[..., None] * alpha * hex_rgb(color)
                layer[..., 3] += cover * alpha
            elif 'linear' in style or 'radial' in style:
                rgb, alpha = gradient_colors(style, color_transform, to_pixels, box)
                layer[..., :3] += cover[..., None] * rgb
                layer[..., 3] += cover * alpha
            else:                               # unsupported fill: make it obvious
                layer[..., :3] += cover[..., None] * np.array([1, 0, 1])
                layer[..., 3] += cover
        np.clip(layer, 0, 1, out=layer)

        # Brush artwork, then strokes, sit on top of the drawing's fills.
        for art, outlines in brush_art:
            cover = coverage(outlines, box)
            style = next(iter(art['fills'].values()))
            color, alpha = ('#ffffff', 1) if white else \
                apply_color(style.get('color', '#000000'), style.get('alpha', 1), color_transform)
            paint = np.zeros_like(layer)
            paint[..., :3] = cover[..., None] * alpha * hex_rgb(color)
            paint[..., 3] = cover * alpha
            layer = paint + layer * (1 - paint[..., 3:4])

        for stroke, shapes in stroke_shapes.items():
            left_, top_, w_, h_ = box
            area = np.zeros((h_, w_ + 2))
            accumulate(area, polyline_lines(shapes, left_, top_))
            # All the stroke's shapes turn the same way, so their sums share one sign.
            cover = np.clip(np.abs(np.cumsum(area, axis=1)[:, :w_]), 0, 1)
            style = d['strokes'].get(str(stroke), {})
            color, alpha = ('#ffffff', 1) if white else \
                apply_color(style.get('color', '#000000'), style.get('alpha', 1), color_transform)
            paint = np.zeros_like(layer)
            paint[..., :3] = cover[..., None] * alpha * hex_rgb(color)
            paint[..., 3] = cover * alpha
            layer = paint + layer * (1 - paint[..., 3:4])
        target.put(layer, box)

    def piece(self, piece, frame, elapsed, color_transform, world, target, white):
        if 'text' in piece:
            return                                 # text is carried as data, not drawn
        matrix, own_color = place(piece, frame)
        world = compose(world, matrix)
        if 'drawing' in piece:
            self.drawing(drawing_at(self.doc, piece, frame), color_transform, world, target, white)
            return
        shown = child_frame(piece, elapsed, self.doc['symbols'][piece['symbol']]['length'])
        inner = compose_color(color_transform, own_color) if own_color else color_transform
        self.symbol(piece['symbol'], shown, inner, world, target, white)

    def symbol(self, name, frame, color_transform=NO_COLOR, world=IDENTITY, target=None, white=False):
        symbol = self.doc['symbols'][name]
        key = next(k for k in symbol['keys'] if k['frame'] <= frame < k['frame'] + k['duration'])
        elapsed = frame - key['frame']

        # Masks first: each becomes a picture whose alpha says where its pieces may show.
        masks = {}
        for piece in key['pieces']:
            if 'mask' in piece:
                masks.setdefault(piece['mask'], Picture(self.width, self.height))
                self.piece(piece, frame, elapsed, NO_COLOR, world, masks[piece['mask']], True)

        group, group_picture = None, None

        def close_group():
            if group_picture is None:
                return
            mask = masks.get(group)
            if mask is not None:                  # an empty mask masks nothing
                group_picture.pixels *= mask.pixels[..., 3:4]
            target.put(group_picture.pixels, (0, 0, self.width, self.height))

        for piece in key['pieces']:
            if 'mask' in piece:
                continue
            clip = piece.get('clip')
            if clip != group:
                close_group()
                group = clip
                group_picture = Picture(self.width, self.height) if clip else None
            self.piece(piece, frame, elapsed, color_transform, world, group_picture or target, white)
        close_group()


class Bounds:
    """The box the SVG renderer would give a frame (every point of every
    drawing shown, masks too, plus `pad`), without building the SVG."""

    def __init__(self, doc):
        self.doc = doc
        self.cache = doc.setdefault('_drawing_points', {})   # drawing name → its points
        self.box = [math.inf, math.inf, -math.inf, -math.inf]

    def points(self, d):
        """Every point the edges name, curve handles included: (n, 2)."""
        coords = [v for _, _, _, path in d['edges'] for seg in segments(path) for cmd in seg for v in cmd[1:]]
        return np.array(coords, dtype=float).reshape(-1, 2)

    def drawing(self, piece, frame, world):
        d = drawing_at(self.doc, piece, frame)
        brushes = self.doc.get('brushes', {})
        if any(style.get('brush') in brushes for style in d['strokes'].values()):
            svg = SvgRenderer(self.doc)          # bent brush art: let the SVG renderer measure it
            svg.drawing(d, NO_COLOR, world, True)
            self.grow(svg.box)
            return
        if d is self.doc['drawings'].get(piece['drawing']):
            pts = self.cache.get(piece['drawing'])
            if pts is None:
                pts = self.cache[piece['drawing']] = self.points(d)
        else:
            pts = self.points(d)                 # partway through a shape tween
        if len(pts):
            a, b, c, dd, tx, ty = world
            xs = a * pts[:, 0] + c * pts[:, 1] + tx
            ys = b * pts[:, 0] + dd * pts[:, 1] + ty
            self.grow([xs.min(), ys.min(), xs.max(), ys.max()])

    def grow(self, box):
        self.box = [min(self.box[0], box[0]), min(self.box[1], box[1]),
                    max(self.box[2], box[2]), max(self.box[3], box[3])]

    def symbol(self, name, frame, world=IDENTITY):
        symbol = self.doc['symbols'][name]
        key = next(k for k in symbol['keys'] if k['frame'] <= frame < k['frame'] + k['duration'])
        elapsed = frame - key['frame']
        for piece in key['pieces']:
            if 'text' in piece:
                continue
            matrix, _ = place(piece, frame)
            inner = compose(world, matrix)
            if 'drawing' in piece:
                self.drawing(piece, frame, inner)
            else:
                shown = child_frame(piece, elapsed, self.doc['symbols'][piece['symbol']]['length'])
                self.symbol(piece['symbol'], shown, inner)


def frame_box(doc, symbol=None, frame=0, pad=20):
    """(x, y, width, height) of a frame, the same as the SVG renderer's."""
    bounds = Bounds(doc)
    bounds.symbol(symbol or doc['root'], frame)
    x0, y0, x1, y1 = bounds.box
    return x0 - pad, y0 - pad, x1 - x0 + 2 * pad, y1 - y0 + 2 * pad


def rasterize(doc, symbol=None, frame=0, height=800, box=None):
    """→ (H, W, 4) premultiplied RGBA array."""
    if box is None:                              # the SVG renderer's box, so both line up
        box = frame_box(doc, symbol, frame)
    x, y, w, h = box
    if not all(map(math.isfinite, box)) or w <= 0 or h <= 0:
        return np.zeros((height, height, 4))       # nothing on this frame: a blank square
    scale = height / h
    width = max(1, round(w * scale))
    view = (scale, 0.0, 0.0, scale, -x * scale, -y * scale)
    r = Rasterizer(doc, view, width, height)
    picture = Picture(width, height)
    r.symbol(symbol or doc['root'], frame, target=picture)
    return picture.pixels


def save_png(pixels, path, background=None):
    alpha = pixels[..., 3:4]
    if background is not None:                   # flatten onto a solid color
        rgb = pixels[..., :3] + (1 - alpha) * hex_rgb(background)
        Image.fromarray(np.round(np.clip(rgb, 0, 1) * 255).astype(np.uint8), 'RGB').save(path)
        return
    rgb = np.where(alpha > 0, pixels[..., :3] / np.maximum(alpha, 1e-12), 0)
    rgba = np.concatenate([rgb, alpha], axis=-1)
    Image.fromarray(np.round(np.clip(rgba, 0, 1) * 255).astype(np.uint8), 'RGBA').save(path)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('object')
    ap.add_argument('out')
    ap.add_argument('--frame', type=int, default=0)
    ap.add_argument('--symbol')
    ap.add_argument('--no-hidden', action='store_true', help="leave out layers the artist switched off (as on Flash's stage)")
    ap.add_argument('--height', type=int, default=800)
    ap.add_argument('--background', help='e.g. #ffffff; default transparent')
    a = ap.parse_args()
    doc = load(a.object, not a.no_hidden)
    save_png(rasterize(doc, a.symbol, a.frame, a.height), a.out, a.background)
    print(a.out)


if __name__ == '__main__':
    main()
