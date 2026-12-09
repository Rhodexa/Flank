"""Art brushes: a brush's artwork bent along a stroke.

Shared by both renderers. Everything here works in the drawing's own
coordinates (pixels); the renderers place the result like any drawing.

The artwork's long axis (`along` says which way it runs) is stretched over
the whole stroke, start to end. Across the stroke the artwork keeps its
shape, scaled by weight ÷ the brush's own size: at the size it was made
for, it shows at its natural width.
"""
import math

import numpy as np

# For each direction: which way through the artwork the stroke travels.
TRAVEL = {'left to right': (1.0, 0.0), 'right to left': (-1.0, 0.0),
          'top to bottom': (0.0, 1.0), 'bottom to top': (0.0, -1.0)}


def strokes(pieces, tolerance=0.05):
    """Stroke pieces (lists of points) → whole strokes, joining pieces that
    meet end to start. A piece that only fits backwards is flipped."""
    def same(p, q):
        return abs(p[0] - q[0]) < tolerance and abs(p[1] - q[1]) < tolerance

    left = [list(piece) for piece in pieces if len(piece) > 1]
    joined = []
    while left:
        stroke = left.pop(0)
        grew = True
        while grew:
            grew = False
            for i, piece in enumerate(left):
                if same(stroke[-1], piece[0]):
                    stroke += piece[1:]
                elif same(stroke[-1], piece[-1]):
                    stroke += piece[::-1][1:]
                elif same(stroke[0], piece[-1]):
                    stroke = piece[:-1] + stroke
                elif same(stroke[0], piece[0]):
                    stroke = piece[::-1][:-1] + stroke
                else:
                    continue
                left.pop(i)
                grew = True
                break
        joined.append(stroke)
    return joined


def bend(art_outlines, brush, weight, stroke):
    """The artwork's outlines (lists of points, artwork coordinates) → the
    same outlines bent along `stroke` (a list of points)."""
    path = np.array(stroke, dtype=float)
    steps = np.hypot(*np.diff(path, axis=0).T)
    keep = np.concatenate([[True], steps > 1e-9])
    path = path[keep]
    if len(path) < 2:
        return []
    distance = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(path, axis=0).T))])
    length = distance[-1]
    # Direction at each point: the average of the segments on either side, so bends stay smooth.
    segment = np.diff(path, axis=0) / np.hypot(*np.diff(path, axis=0).T)[:, None]
    tangent = np.vstack([segment[:1], segment[:-1] + segment[1:], segment[-1:]])
    tangent /= np.maximum(np.hypot(*tangent.T), 1e-12)[:, None]

    travel = np.array(TRAVEL[brush['along']])
    side = np.array([-travel[1], travel[0]])           # the artwork's own "right", seen travelling
    width, height = brush['width'], brush['height']
    corners = np.array([[0, 0], [width, 0], [0, height], [width, height]], dtype=float)
    start = (corners @ travel).min()
    span = (corners @ travel).max() - start
    middle = np.array([width / 2, height / 2])
    across_scale = weight / brush['size']

    bent = []
    for outline in art_outlines:
        points = dense(np.array(outline, dtype=float), span / 400)
        along = (points @ travel - start) / span * length
        across = ((points - middle) @ side) * across_scale
        x = np.interp(along, distance, path[:, 0])
        y = np.interp(along, distance, path[:, 1])
        tx = np.interp(along, distance, tangent[:, 0])
        ty = np.interp(along, distance, tangent[:, 1])
        norm = np.maximum(np.hypot(tx, ty), 1e-12)
        tx, ty = tx / norm, ty / norm
        # Past either end, carry on straight.
        before, after = along < 0, along > length
        x[before] += along[before] * tx[before]
        y[before] += along[before] * ty[before]
        x[after] += (along[after] - length) * tx[after]
        y[after] += (along[after] - length) * ty[after]
        # The stroke's right-hand side (screen y points down).
        bent.append(list(zip(x - ty * across, y + tx * across)))
    return bent


def dense(points, step):
    """Add points so none are more than `step` apart: bending a long straight
    line has to bend it in many places."""
    out = [points[:1]]
    for a, b in zip(points, points[1:]):
        n = max(1, math.ceil(math.hypot(*(b - a)) / step))
        t = np.arange(1, n + 1)[:, None] / n
        out.append(a + (b - a) * t)
    return np.vstack(out)
