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

Rough first version: correct, not fast (pure Python loops per edge).
"""
import argparse
import json
import math
from pathlib import Path

import numpy as np
from PIL import Image

from render import (IDENTITY, NO_COLOR, apply_color, compose, compose_color,
                    render as svg_render, reverse, segments)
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
    """Add each line's signed area to the cells it crosses (font-rs's method).

    `area` is (rows, columns + 2); `lines` are (x0, y0, x1, y1) in the
    array's own pixel coordinates, all inside it.
    """
    for x0, y0, x1, y1 in lines:
        if abs(y0 - y1) < 1e-9:
            continue
        direction = 1.0
        if y0 > y1:
            x0, y0, x1, y1 = x1, y1, x0, y0
            direction = -1.0
        slope = (x1 - x0) / (y1 - y0)
        x = x0
        for row in range(int(y0), min(area.shape[0], math.ceil(y1))):
            dy = min(row + 1, y1) - max(row, y0)
            x_next = x + slope * dy
            d = dy * direction
            left, right = (x, x_next) if x < x_next else (x_next, x)
            left_floor = math.floor(left)
            left_i = int(left_floor)
            right_i = math.ceil(right)
            line = area[row]
            if right_i <= left_i + 1:              # stays inside one pixel column
                middle = 0.5 * (x + x_next) - left_floor
                line[left_i] += d - d * middle
                line[left_i + 1] += d * middle
            else:                                  # crosses several columns
                s = 1.0 / (right - left)
                left_frac = left - left_floor
                a0 = 0.5 * s * (1 - left_frac) ** 2
                right_frac = right - right_i + 1
                am = 0.5 * s * right_frac ** 2
                line[left_i] += d * a0
                if right_i == left_i + 2:
                    line[left_i + 1] += d * (1 - a0 - am)
                else:
                    a1 = s * (1.5 - left_frac)
                    line[left_i + 1] += d * (a1 - a0)
                    line[left_i + 2:right_i - 1] += d * s
                    a2 = a1 + (right_i - left_i - 3) * s
                    line[right_i - 1] += d * (1 - a2 - am)
                line[right_i] += d * am
            x = x_next


def coverage(polylines, box):
    """How much of each pixel in `box` the closed edge set covers (0..1)."""
    left, top, width, height = box
    area = np.zeros((height, width + 2))
    lines = []
    for points in polylines:
        for (xa, ya), (xb, yb) in zip(points, points[1:]):
            lines.append((xa - left, ya - top, xb - left, yb - top))
    accumulate(area, lines)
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
            accumulate(area, [(xa - left_, ya - top_, xb - left_, yb - top_)
                              for shape in shapes for (xa, ya), (xb, yb) in zip(shape, shape[1:])])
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


def rasterize(doc, symbol=None, frame=0, height=800, box=None):
    """→ (H, W, 4) premultiplied RGBA array."""
    if box is None:                              # reuse the SVG renderer's box so both line up
        _, box = svg_render(doc, symbol, frame)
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
