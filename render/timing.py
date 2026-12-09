"""Flash's timing rules, shared by every renderer.

- which frame of a symbol a piece shows (loop / play once / single frame)
- where a tweened piece sits, and its color, at a given frame (classic tweens)
- what a morphing drawing looks like at a given frame (shape tweens)

Tween math reworked from Nirik's devtools/flash/evaluate.py (Flank never
imports it): Flash splits each pose into scale, skew and rotation, blends
those, and moves the transformation point in a straight line, so things
swing around their pivot instead of shrinking through the middle.
"""
import math
import re

IDENTITY = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)
NO_COLOR = [1, 1, 1, 1, 0, 0, 0, 0]


def child_frame(piece, elapsed, length):
    """Which frame of its symbol a piece shows, `elapsed` frames into its key."""
    start, loop = piece.get('start', 0), piece.get('loop', 'loop')
    if loop == 'single frame':
        # Past the symbol's end wraps around, as looping does (MLP924_026's bell
        # asks for frame 5 of 5). Not yet checked against Flash.
        return start % length
    if loop == 'play once':
        return min(start + elapsed, length - 1)
    return (start + elapsed) % length


def place(piece, frame):
    """(matrix, color transform or None) of a piece at `frame` of its symbol."""
    matrix = tuple(piece.get('matrix', IDENTITY))
    color = piece.get('color')
    tween = piece.get('tween')
    if not tween or 'to' not in tween:          # none, or a shape tween (see drawing_at)
        return matrix, color
    progress = (frame - tween['frame']) / tween['length']
    ease = tween.get('ease', 0)
    k = {name: eased(progress, ease, name) for name in ('position', 'rotation', 'scale', 'color')}
    end = tween['to']
    matrix = tween_matrix(matrix, tuple(end.get('matrix', IDENTITY)),
                          tuple(tween.get('pivot', (0, 0))), tuple(end.get('pivot', tween.get('pivot', (0, 0)))),
                          k, tween.get('rotate', 'auto'), tween.get('turns', 0))
    if color is not None or 'color' in end:
        start_color = color or NO_COLOR
        end_color = end.get('color', NO_COLOR)
        color = [a + (b - a) * k['color'] for a, b in zip(start_color, end_color)]
    return matrix, color


def tween_progress(tween, frame, what):
    return eased((frame - tween['frame']) / tween['length'], tween.get('ease', 0), what)


def drawing_at(doc, piece, frame):
    """The drawing a piece shows at `frame`. On its key, its own drawing;
    partway through a shape tween, a blend of the tween's morph pair (two
    drawings with the same edges in the same order). Flash's morph is close
    to the real drawings but not exact, so keys always show the real one."""
    tween = piece.get('tween')
    if not tween or 'morph' not in tween or frame <= tween['frame']:
        return doc['drawings'][piece['drawing']]
    start, end = (doc['drawings'][d] for d in tween['morph'])
    return morph(start, end, tween_progress(tween, frame, 'all'))


NUMBER = re.compile(r'[-+]?\d+(?:\.\d+)?')


def morph(a, b, k):
    """Blend two drawings with matching edges: every number in every edge
    moves from a to b, every style color from a's to b's."""
    if k <= 0:
        return a
    if k >= 1:
        return b
    edges = []
    for edge_a, edge_b in zip(a['edges'], b['edges']):
        targets = iter(float(n) for n in NUMBER.findall(edge_b[3]))
        path = NUMBER.sub(lambda m: '%.2f' % (float(m.group()) + (next(targets) - float(m.group())) * k), edge_a[3])
        edges.append(edge_a[:3] + [path])
    return {'fills': {key: blend_style(style, b['fills'].get(key, style), k) for key, style in a['fills'].items()},
            'strokes': {key: blend_style(style, b['strokes'].get(key, style), k) for key, style in a['strokes'].items()},
            'edges': edges}


def blend_style(a, b, k):
    if set(a) != set(b):                     # different kinds of paint: switch halfway
        return a if k < 0.5 else b
    out = {}
    for key, value in a.items():
        other = b[key]
        if key == 'color':
            out[key] = blend_color(value, other, k)
        elif isinstance(value, (int, float)) and isinstance(other, (int, float)):
            out[key] = value + (other - value) * k
        elif key in ('linear', 'radial') and len(value['stops']) == len(other['stops']):
            out[key] = {'matrix': [x + (y - x) * k for x, y in zip(value['matrix'], other['matrix'])],
                        'stops': [[s[0] + (t[0] - s[0]) * k, blend_color(s[1], t[1], k), s[2] + (t[2] - s[2]) * k]
                                  for s, t in zip(value['stops'], other['stops'])]}
        else:
            out[key] = value if k < 0.5 else other
    return out


def blend_color(a, b, k):
    rgb_a = [int(a[i:i + 2], 16) for i in (1, 3, 5)]
    rgb_b = [int(b[i:i + 2], 16) for i in (1, 3, 5)]
    return '#%02X%02X%02X' % tuple(round(x + (y - x) * k) for x, y in zip(rgb_a, rgb_b))


# ── easing ──────────────────────────────────────────────────────────────────

def eased(progress, ease, what):
    """Flash easing. `ease` is Flash's stored `acceleration`: 100 is a slow START
    (ease in), -100 a slow END (ease out). The stored sign is the opposite of
    what the name suggests: Rhode spotted it on the castle doors, and custom
    ease-out curves carry -100 beside them. Or custom curves
    {target: [[x, y], ...]} with target all/position/rotation/scale/color."""
    if isinstance(ease, dict):
        curve = ease.get(what) or ease.get('all')
        return curve_at(curve, progress) if curve else progress
    e = -ease / 100
    return (1 + e) * progress - e * progress * progress


def curve_at(points, x):
    """y of Flash's custom ease curve at x. Points are anchor, handle, handle,
    anchor, handle, handle, anchor... (cubic Béziers end to end)."""
    for i in range(0, len(points) - 3, 3):
        p0, p1, p2, p3 = points[i:i + 4]
        if x <= p3[0] or i + 4 >= len(points):
            lo, hi = 0.0, 1.0                   # find t where the curve's x equals x
            for _ in range(40):
                t = (lo + hi) / 2
                if bezier(p0[0], p1[0], p2[0], p3[0], t) < x:
                    lo = t
                else:
                    hi = t
            return bezier(p0[1], p1[1], p2[1], p3[1], (lo + hi) / 2)
    return x


def bezier(a, b, c, d, t):
    u = 1 - t
    return u * u * u * a + 3 * u * u * t * b + 3 * u * t * t * c + t * t * t * d


# ── matrices ────────────────────────────────────────────────────────────────

def apply(m, x, y):
    a, b, c, d, tx, ty = m
    return a * x + c * y + tx, b * x + d * y + ty


def decompose(m):
    """(scale x, scale y, skew x, skew y) as Flash's Transform panel sees it."""
    a, b, c, d = m[:4]
    return math.hypot(a, b), math.hypot(c, d), math.atan2(-c, d), math.atan2(b, a)


def tween_matrix(m0, m1, pivot0, pivot1, k, rotate='auto', turns=0):
    sx0, sy0, kx0, ky0 = decompose(m0)
    sx1, sy1, kx1, ky1 = decompose(m1)
    wrap = lambda angle: math.remainder(angle, math.tau)
    turn = wrap(ky1 - ky0)                     # the short way round, unless told otherwise
    if rotate == 'clockwise':
        turn = (turn if turn > 0 else turn + math.tau) + math.tau * turns
    elif rotate in ('counter-clockwise', 'counterclockwise'):
        turn = (turn if turn < 0 else turn - math.tau) - math.tau * turns
    skew = wrap((kx1 - ky1) - (kx0 - ky0))
    sx = sx0 + (sx1 - sx0) * k['scale']
    sy = sy0 + (sy1 - sy0) * k['scale']
    kx = kx0 + turn * k['rotation'] + skew * k['scale']
    ky = ky0 + turn * k['rotation']
    m = (sx * math.cos(ky), sx * math.sin(ky), -sy * math.sin(kx), sy * math.cos(kx), 0.0, 0.0)
    # The pivot travels in a straight line; everything else hangs off it.
    w0, w1 = apply(m0, *pivot0), apply(m1, *pivot1)
    kp = k['position']
    px, py = pivot0[0] + (pivot1[0] - pivot0[0]) * kp, pivot0[1] + (pivot1[1] - pivot0[1]) * kp
    wx, wy = w0[0] + (w1[0] - w0[0]) * kp, w0[1] + (w1[1] - w0[1]) * kp
    lx, ly = apply(m, px, py)
    return m[:4] + (wx - lx, wy - ly)
