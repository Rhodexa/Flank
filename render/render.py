"""Symbol object → SVG (and PNG with --png).

  python3 render/render.py OBJECT_FOLDER OUT.svg [--frame N] [--symbol NAME] [--png OUT.png]

Closed shapes are built here, at drawing time, from the stored edges: each
fill gathers the edges that have it on their left or right side and chains
them into loops. Nothing is stored back.

Edge chaining reworked from FLA-RE's fla_inspect.py; Flank never imports it.
"""
import argparse
import json
import re
import subprocess
from pathlib import Path

from document import load
from brush import bend, strokes as join_strokes
from timing import child_frame, drawing_at, place

# Flash edge commands: ! move, | or / line, [ or ] curve.
TOKEN = re.compile(r'[!|/\[\]]|S\d+|#[0-9A-Fa-f]+(?:\.[0-9A-Fa-f]+)?|[-+]?\d+(?:\.\d+)?')
IDENTITY = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)
NO_COLOR = [1, 1, 1, 1, 0, 0, 0, 0]


# ── edges ───────────────────────────────────────────────────────────────────

def number(tok):
    if tok[0] != '#':
        return float(tok) / 20
    whole, _, frac = tok[1:].partition('.')
    v = int(whole, 16)
    if v >= 0x800000:                       # 24-bit two's complement
        v -= 0x1000000
    # The fraction is two hex digits with trailing zeros dropped: '.D' is 0xD0.
    return (v + int(frac.ljust(2, '0'), 16) / 256) / 20


_SEGMENTS = {}


def segments(path):
    """Flash edge string → segments, each a list starting with ('M', x, y).
    Read once per edge string: a shot draws the same edges on every frame.
    The result is shared, so callers must not change it."""
    segs = _SEGMENTS.get(path)
    if segs is None:
        segs = _SEGMENTS[path] = read_segments(path)
    return segs


def read_segments(path):
    toks = [k for k in TOKEN.findall(path) if k[0] != 'S']
    segs, cur, i = [], None, 0
    while i < len(toks):
        c = toks[i]
        if c == '!':
            cur = [('M', number(toks[i + 1]), number(toks[i + 2]))]
            segs.append(cur)
            i += 3
        elif c in '|/':
            cur.append(('L', number(toks[i + 1]), number(toks[i + 2])))
            i += 3
        elif c in '[]':
            cur.append(('Q', *(number(v) for v in toks[i + 1:i + 5])))
            i += 5
        else:
            i += 1
    return [s for s in segs if len(s) > 1]


def end(seg):
    return seg[-1][-2:]


def points(seg, steps=12):
    """A segment → its points, curves sampled in `steps` pieces."""
    out = [seg[0][1:]]
    for c in seg[1:]:
        if c[0] == 'L':
            out.append(c[1:])
            continue
        (x0, y0), (cx, cy, x1, y1) = out[-1], c[1:]
        for i in range(1, steps + 1):
            t = i / steps
            u = 1 - t
            out.append((u * u * x0 + 2 * u * t * cx + t * t * x1, u * u * y0 + 2 * u * t * cy + t * t * y1))
    return out


def reverse(seg):
    pts = [seg[0][1:]] + [c[-2:] for c in seg[1:]]
    out = [('M', *pts[-1])]
    for k in range(len(seg) - 1, 0, -1):
        c = seg[k]
        out.append(('L', *pts[k - 1]) if c[0] == 'L' else ('Q', c[1], c[2], *pts[k - 1]))
    return out


def chain(segs, eps=0.1):
    """Join segments end to start into loops → SVG path data."""
    key = lambda x, y: (round(x / eps), round(y / eps))
    starts = {}
    for i, s in enumerate(segs):
        starts.setdefault(key(*s[0][1:]), []).append(i)
    used, loops = set(), []
    for i in range(len(segs)):
        if i in used:
            continue
        loop = [i]
        used.add(i)
        while True:
            nxt = [j for j in starts.get(key(*end(segs[loop[-1]])), []) if j not in used]
            if not nxt or key(*end(segs[loop[-1]])) == key(*segs[loop[0]][0][1:]):
                break
            used.add(nxt[0])
            loop.append(nxt[0])
        loops.append(loop)
    out = []
    for loop in loops:
        parts = ['M%.2f %.2f' % segs[loop[0]][0][1:]]
        for i in loop:
            for c in segs[i][1:]:
                parts.append(('L%.2f %.2f' % c[1:]) if c[0] == 'L' else ('Q%.2f %.2f %.2f %.2f' % c[1:]))
        out.append(' '.join(parts) + ' Z')
    return ' '.join(out)


# ── colors ──────────────────────────────────────────────────────────────────

def apply_color(hex_color, alpha, xf):
    rgb = [int(hex_color[i:i + 2], 16) for i in (1, 3, 5)]
    rgb = [max(0, min(255, round(v * xf[k] + xf[4 + k]))) for k, v in enumerate(rgb)]
    a = max(0.0, min(1.0, alpha * xf[3] + xf[7] / 255))
    return '#%02x%02x%02x' % tuple(rgb), a


def compose_color(outer, inner):
    """inner applied first, then outer."""
    return [outer[k] * inner[k] for k in range(4)] + \
           [outer[k] * inner[4 + k] + outer[4 + k] for k in range(4)]


def compose(p, c):
    pa, pb, pc, pd, ptx, pty = p
    ca, cb, cc, cd, ctx, cty = c
    return (pa * ca + pc * cb, pb * ca + pd * cb, pa * cc + pc * cd, pb * cc + pd * cd,
            pa * ctx + pc * cty + ptx, pb * ctx + pd * cty + pty)


# ── drawing ─────────────────────────────────────────────────────────────────

class Renderer:
    def __init__(self, doc, colors=True):
        self.doc = doc
        self.colors = colors
        self.defs = []
        self.ids = 0
        self.box = [float('inf'), float('inf'), float('-inf'), float('-inf')]

    def new_id(self, prefix):
        self.ids += 1
        return f'{prefix}{self.ids}'

    def grow_box(self, segs, world):
        a, b, c, d, tx, ty = world
        for s in segs:
            for cmd in s:
                for x, y in zip(cmd[1::2], cmd[2::2]):
                    X, Y = a * x + c * y + tx, b * x + d * y + ty
                    self.box = [min(self.box[0], X), min(self.box[1], Y),
                                max(self.box[2], X), max(self.box[3], Y)]

    def paint(self, style, xf):
        """A fill or stroke style → SVG paint attributes."""
        if 'color' in style:
            col, a = apply_color(style['color'], style.get('alpha', 1), xf)
            return col, a
        g = style.get('linear') or style.get('radial')
        if g is None:
            return '#ff00ff', 1                        # unsupported: make it obvious
        gid = self.new_id('grad')
        m = ','.join(str(v) for v in g['matrix'])
        stops = ''.join('<stop offset="%.4f" stop-color="%s" stop-opacity="%.4f"/>'
                        % (r, *apply_color(c, a, xf)) for r, c, a in g['stops'])
        if 'linear' in style:
            self.defs.append(f'<linearGradient id="{gid}" gradientUnits="userSpaceOnUse" '
                             f'x1="-819.2" y1="0" x2="819.2" y2="0" gradientTransform="matrix({m})">{stops}</linearGradient>')
        else:
            self.defs.append(f'<radialGradient id="{gid}" gradientUnits="userSpaceOnUse" '
                             f'cx="0" cy="0" r="819.2" gradientTransform="matrix({m})">{stops}</radialGradient>')
        return f'url(#{gid})', 1

    def drawing(self, d, xf, world, white):
        fills, strokes, brushed = {}, {}, {}
        brushes = self.doc.get('brushes', {})
        for left, right, stroke, path in d['edges']:
            segs = segments(path)
            self.grow_box(segs, world)
            if left:
                fills.setdefault(left, []).extend(segs)
            if right:
                fills.setdefault(right, []).extend(reverse(s) for s in segs)
            if stroke and d['strokes'].get(str(stroke), {}).get('brush') in brushes:
                brushed.setdefault(stroke, []).extend(segs)
            elif stroke:
                strokes.setdefault(stroke, []).extend(segs)
        out = []
        for f, segs in fills.items():
            if white:
                col, a = '#ffffff', 1
            else:
                col, a = self.paint(d['fills'].get(str(f), {'color': '#000000'}), xf)
            out.append(f'<path d="{chain(segs)}" fill="{col}" fill-opacity="{a:.3f}" fill-rule="evenodd"/>')
        # An art brush's stroke is its artwork bent along the line, on top of the fills.
        for stroke, segs in brushed.items():
            style = d['strokes'][str(stroke)]
            brush = brushes[style['brush']]
            for whole in join_strokes([points(seg) for seg in segs]):
                for art_id in brush['art']:
                    art = self.doc['drawings'][art_id]
                    outlines = [points(seg if left else reverse(seg))
                                for left, _, _, path in art['edges'] for seg in segments(path)]
                    bent = bend(outlines, brush, style.get('weight', brush['size']), whole)
                    self.grow_box([[('M', *o[0])] + [('L', *q) for q in o[1:]] for o in bent if o], world)
                    col, a = ('#ffffff', 1) if white else \
                        self.paint(next(iter(art['fills'].values())), xf)
                    data = ' '.join('M' + ' L'.join('%.2f %.2f' % q for q in o) + ' Z' for o in bent if o)
                    out.append(f'<path d="{data}" fill="{col}" fill-opacity="{a:.3f}"/>')
        if not white:
            for s, segs in strokes.items():
                st = d['strokes'].get(str(s), {'color': '#000000', 'weight': 1})
                col, a = self.paint(st, xf)
                caps = {'none': 'butt'}.get(st.get('caps'), st.get('caps', 'round'))
                path = ' '.join(' '.join(('M%.2f %.2f' % c[1:]) if c[0] == 'M' else
                                         ('L%.2f %.2f' % c[1:]) if c[0] == 'L' else
                                         ('Q%.2f %.2f %.2f %.2f' % c[1:]) for c in seg) for seg in segs)
                out.append(f'<path d="{path}" fill="none" stroke="{col}" stroke-opacity="{a:.3f}" '
                           f'stroke-width="{max(st.get("weight", 1), 0.1)}" stroke-linecap="{caps}" stroke-linejoin="round"/>')
        return out

    def piece(self, p, frame, elapsed, xf, world, white):
        if 'text' in p:
            return []                              # text is carried as data, not drawn
        m, own_color = place(p, frame)
        world = compose(world, m)
        if 'drawing' in p:
            body = self.drawing(drawing_at(self.doc, p, frame), xf, world, white)
        else:
            f = child_frame(p, elapsed, self.doc['symbols'][p['symbol']]['length'])
            inner = compose_color(xf, own_color) if own_color and self.colors else xf
            body = self.symbol(p['symbol'], f, inner, world, white)
        if not body:
            return []
        if m == IDENTITY:
            return body
        return ['<g transform="matrix(%s)">' % ','.join('%.5g' % v for v in m)] + body + ['</g>']

    def symbol(self, name, frame, xf=NO_COLOR, world=IDENTITY, white=False):
        sym = self.doc['symbols'][name]
        key = next(k for k in sym['keys'] if k['frame'] <= frame < k['frame'] + k['duration'])
        elapsed = frame - key['frame']
        masks, clipped, out = {}, {}, []
        for p in key['pieces']:
            if 'mask' in p:
                masks.setdefault(p['mask'], []).extend(self.piece(p, frame, elapsed, NO_COLOR, world, True))
            elif 'clip' in p:
                if p['clip'] not in clipped:
                    clipped[p['clip']] = []
                    out.append(('clip', p['clip']))
                clipped[p['clip']].extend(self.piece(p, frame, elapsed, xf, world, white))
            else:
                out.extend(self.piece(p, frame, elapsed, xf, world, white))
        lines = []
        for item in out:
            if isinstance(item, tuple):
                body = clipped[item[1]]
                mask = masks.get(item[1])
                if not mask:                           # an empty mask masks nothing
                    lines.extend(body)
                    continue
                mid = self.new_id('mask')
                self.defs.append(f'<mask id="{mid}" maskUnits="userSpaceOnUse" x="-5000" y="-5000" '
                                 f'width="10000" height="10000">' + ''.join(mask) + '</mask>')
                lines += [f'<g mask="url(#{mid})">'] + body + ['</g>']
            else:
                lines.append(item)
        return lines


def render(doc, symbol=None, frame=0, pad=20, box=None, colors=True):
    r = Renderer(doc, colors)
    body = r.symbol(symbol or doc['root'], frame)
    x0, y0, x1, y1 = box or r.box
    x0, y0, w, h = x0 - pad, y0 - pad, x1 - x0 + 2 * pad, y1 - y0 + 2 * pad
    svg = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{x0:.2f} {y0:.2f} {w:.2f} {h:.2f}" '
           f'width="{w:.0f}" height="{h:.0f}">']
    if r.defs:
        svg += ['<defs>'] + r.defs + ['</defs>']
    return '\n'.join(svg + body + ['</svg>']), (x0, y0, w, h)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('object')
    ap.add_argument('out')
    ap.add_argument('--frame', type=int, default=0)
    ap.add_argument('--symbol')
    ap.add_argument('--no-hidden', action='store_true', help="leave out layers the artist switched off (as on Flash's stage)")
    ap.add_argument('--png')
    ap.add_argument('--height', type=int, default=800, help='PNG height in pixels')
    a = ap.parse_args()
    doc = load(a.object, not a.no_hidden)
    svg, view = render(doc, a.symbol, a.frame)
    Path(a.out).write_text(svg)
    print(f'{a.out}: viewBox {" ".join("%.1f" % v for v in view)}')
    if a.png:
        subprocess.run(['magick', '-background', 'none', '-density', '96', a.out,
                        '-resize', f'x{a.height}', a.png], check=True)
        print(a.png)


if __name__ == '__main__':
    main()
