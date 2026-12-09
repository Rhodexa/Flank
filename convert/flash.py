"""Flash → symbol object (format draft 0, see ../format/symbol-object.md).

  python3 convert/flash.py FILE.fla "SYMBOL" OUT_FOLDER

Writes the symbol object as a folder (convert/folder.py).

Reads XFL files (zip + XML) and binary pre-CS5 files (binary.py turns those
into the same XML elements). Converts SYMBOL and every symbol it uses, all keys.

Reworked from FLA-RE's fla_inspect.py (zip fix, group matrix rule); Flank
never imports FLA-RE.
"""
import hashlib
import io
import json
import re
import struct
import sys
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

from folder import write as write_folder

FLASH_NAMESPACE = '{http://ns.adobe.com/xfl/2008/}'
NO_TRANSFORM = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)      # a, b, c, d, tx, ty


def tag(name):
    """Flash's XML names carry a namespace prefix: tag('DOMFrame') is the full name."""
    return FLASH_NAMESPACE + name


# ── reading the file ────────────────────────────────────────────────────────

def open_flash_file(path):
    """({symbol name: XML element} for every symbol in the file, notes,
    {index: brush parameters} for Animate's Paint Brush tool)."""
    data = Path(path).read_bytes()
    if data[:4] == b'\xd0\xcf\x11\xe0':                # a binary (pre-CS5) file
        from binary import read_binary
        return (*read_binary(path), {})                # older than the Paint Brush tool
    # Adobe writes a wrong size into many FLA zips; Python's zip reader trusts
    # it and fails. Rewrite it to the real size before opening.
    if data[-22:-18] == b'PK\x05\x06':
        end_record = len(data) - 22
        directory_start = struct.unpack_from('<I', data, end_record + 16)[0]
        data = bytearray(data)
        struct.pack_into('<I', data, end_record + 12, end_record - directory_start)
        data = bytes(data)
    symbols, brushes = {}, {}
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        for file_name in archive.namelist():
            if file_name.startswith('LIBRARY/') and file_name.endswith('.xml'):
                symbol_xml = ET.fromstring(archive.read(file_name))
                symbols[symbol_xml.get('name', file_name)] = symbol_xml
            elif file_name == 'PaintBrushDefinitions.xml':
                for definition in ET.fromstring(archive.read(file_name)):
                    brushes[definition.get('index')] = json.loads(definition.get('brushParam'))
    return symbols, set(), brushes


def find_symbol(symbols, name):
    """Accept a full library path or just the symbol's own name."""
    if name in symbols:
        return name
    matches = [full for full in symbols if full.split('/')[-1] == name or full.endswith('/' + name)]
    if len(matches) != 1:
        sys.exit(f'symbol {name!r}: {len(matches)} matches')
    return matches[0]


def read_matrix(xml):
    """The <matrix> of a Flash element as (a, b, c, d, tx, ty)."""
    wrapper = xml.find(tag('matrix'))
    values = wrapper.find(tag('Matrix')) if wrapper is not None else None
    if values is None:
        return NO_TRANSFORM
    return tuple(float(values.get(key, default)) for key, default in
                 (('a', 1), ('b', 0), ('c', 0), ('d', 1), ('tx', 0), ('ty', 0)))


def combine(outer, inner):
    """One matrix doing `inner` first, then `outer`."""
    oa, ob, oc, od, otx, oty = outer
    ia, ib, ic, id_, itx, ity = inner
    return (oa * ia + oc * ib, ob * ia + od * ib,
            oa * ic + oc * id_, ob * ic + od * id_,
            oa * itx + oc * ity + otx, ob * itx + od * ity + oty)


def read_color_transform(xml):
    """Flash's color effect on an instance → [r, g, b, a multipliers, r, g, b, a offsets], or None."""
    wrapper = xml.find(tag('color'))
    effect = wrapper.find(tag('Color')) if wrapper is not None else None
    if effect is None:
        return None
    value = lambda key, default: float(effect.get(key, default))
    multipliers = [value('redMultiplier', 1), value('greenMultiplier', 1),
                   value('blueMultiplier', 1), value('alphaMultiplier', 1)]
    offsets = [value('redOffset', 0), value('greenOffset', 0),
               value('blueOffset', 0), value('alphaOffset', 0)]
    if effect.get('tintMultiplier') is not None:          # tint: blend toward a color
        amount = value('tintMultiplier', 0)
        tint = effect.get('tintColor', '#000000')
        tint_rgb = [int(tint[i:i + 2], 16) for i in (1, 3, 5)]
        multipliers[:3] = [1 - amount] * 3
        offsets[:3] = [channel * amount for channel in tint_rgb]
    if effect.get('brightness') is not None:              # brightness: toward black or white
        amount = value('brightness', 0)
        multipliers[:3] = [1 - abs(amount)] * 3
        offsets[:3] = [255 * amount if amount > 0 else 0] * 3
    transform = multipliers + offsets
    if transform == [1, 1, 1, 1, 0, 0, 0, 0]:
        return None
    return color_effect([round(number, 4) for number in transform])


def color_effect(transform):
    """[r, g, b, a multipliers, r, g, b, a offsets] → what Flash's color panel
    would call it: {"tint": "#RRGGBB", "amount": 0.4}, {"alpha": 0.2}, both, or,
    when it is neither, {"multiply": [r, g, b, a], "add": [r, g, b, a]}
    (offsets 0–255). Written the way an artist would set it, so a search for a
    color finds the tints that use it."""
    multiply, add = transform[:4], transform[4:]
    effect = {}
    if multiply[:3] != [1, 1, 1] or any(add[:3]):
        amount = 1 - multiply[0]
        if multiply[0] == multiply[1] == multiply[2] and 0 < amount <= 1:
            color = [round(add[k] / amount) for k in range(3)]
            if all(0 <= c <= 255 for c in color) and \
                    all(abs(color[k] * amount - add[k]) < 0.01 for k in range(3)):
                effect['tint'] = '#%02X%02X%02X' % tuple(color)
                effect['amount'] = round(amount, 4)
        if 'tint' not in effect:
            return {'multiply': multiply, 'add': add}
    if add[3]:
        return {'multiply': multiply, 'add': add}
    if multiply[3] != 1:
        effect['alpha'] = multiply[3]
    return effect


HEX_NUMBER = re.compile(r'#([0-9A-Fa-f]+)(?:\.([0-9A-Fa-f]+))?')


def decimal_edges(path):
    """Flash's edge string with its hex numbers (#F1.EE: 241 and 0xEE/256
    twips) written as decimals (241.9297), so nothing in a drawing but its
    colors starts with '#'. Rounded to 1/10000 twip: far below a pixel."""
    def decimal(match):
        whole = int(match.group(1), 16)
        if whole >= 0x800000:                      # 24-bit two's complement
            whole -= 0x1000000
        fraction = int((match.group(2) or '0').ljust(2, '0'), 16) / 256
        return ('%.4f' % (whole + fraction)).rstrip('0').rstrip('.')
    return HEX_NUMBER.sub(decimal, path)


def pivot(element):
    """An element's transformation point (its pivot), in its own coordinates."""
    wrapper = element.find(tag('transformationPoint'))
    point = wrapper.find(tag('Point')) if wrapper is not None else None
    if point is None:
        return (0.0, 0.0)
    return (float(point.get('x', 0)), float(point.get('y', 0)))


def read_ease(flash_frame):
    """A tween's ease: {'ease': number or custom curves}, or {} for even speed."""
    curves = {}
    for curve in flash_frame.iter(tag('CustomEase')):
        curves[curve.get('target', 'all')] = [[float(p.get('x', 0)), float(p.get('y', 0))]
                                              for p in curve.findall(tag('Point'))]
    if curves:
        return {'ease': curves}
    if float(flash_frame.get('acceleration', 0)):
        return {'ease': float(flash_frame.get('acceleration'))}
    return {}


def morph_point(text):
    """A point of Flash's saved morph → (x, y) in twips. Morph numbers count
    256 twips per unit (#2.C8 is 712 twips)."""
    def value(part):
        part = part.strip()
        if not part.startswith('#'):
            return float(part)
        whole, _, fraction = part[1:].partition('.')
        number = int(whole, 16)
        if number >= 0x800000:                     # 24-bit two's complement
            number -= 0x1000000
        # Two hex digits with trailing zeros dropped: '#0.D' is 0xD0 / 256.
        return number + int(fraction.ljust(2, '0'), 16) / 256
    x, y = text.split(',')
    return value(x) * 256, value(y) * 256


def invert(m):
    a, b, c, d, tx, ty = m
    det = a * d - b * c
    return (d / det, -b / det, -c / det, a / det, (c * ty - d * tx) / det, (b * tx - a * ty) / det)


def twips_text(matrix, point):
    """A twips point through a pixel matrix (its offsets are pixels), as edge text."""
    a, b, c, d, tx, ty = matrix
    x, y = point
    out = (a * x + c * y + tx * 20, b * x + d * y + ty * 20)
    return tuple(('%.2f' % v).rstrip('0').rstrip('.') for v in out)


def frame_at(layer, frame):
    """The Flash frame of `layer` that is showing at `frame`, or None."""
    for flash_frame in layer.findall(tag('frames') + '/' + tag('DOMFrame')):
        first = int(flash_frame.get('index', 0))
        if first <= frame < first + int(flash_frame.get('duration', 1)):
            return flash_frame
    return None


# ── drawings ────────────────────────────────────────────────────────────────

def read_fill(fill_xml):
    solid = fill_xml.find(tag('SolidColor'))
    if solid is not None:
        fill = {'color': solid.get('color', '#000000')}
        if solid.get('alpha') is not None and float(solid.get('alpha')) < 1:
            fill['alpha'] = float(solid.get('alpha'))
        return fill
    for kind in ('LinearGradient', 'RadialGradient'):
        gradient = fill_xml.find(tag(kind))
        if gradient is not None:
            stops = [[float(stop.get('ratio', 0)), stop.get('color', '#000000'), float(stop.get('alpha', 1))]
                     for stop in gradient.findall(tag('GradientEntry'))]
            name = 'linear' if kind == 'LinearGradient' else 'radial'
            return {name: {'matrix': list(read_matrix(gradient)), 'stops': stops}}
    what = next(iter(fill_xml)).tag.replace(FLASH_NAMESPACE, '') if len(fill_xml) else 'empty'
    return {'unsupported': what}


def read_stroke(stroke_xml):
    style = next(iter(stroke_xml), None)
    if style is None:
        return {'unsupported': 'empty'}
    stroke = {'weight': float(style.get('weight', 1)), 'caps': style.get('caps', 'round')}
    wrapper = style.find(tag('fill'))
    solid = wrapper.find(tag('SolidColor')) if wrapper is not None else None
    stroke['color'] = solid.get('color', '#000000') if solid is not None else '#000000'
    if solid is not None and solid.get('alpha') is not None and float(solid.get('alpha')) < 1:
        stroke['alpha'] = float(solid.get('alpha'))
    if style.tag == tag('PaintBrushStroke'):
        stroke['brush_definition'] = style.get('paintBrushDefinition')   # → a brush, in Converter.add_drawing
    elif style.tag != tag('SolidStroke'):
        stroke['kind'] = style.tag.replace(FLASH_NAMESPACE, '')
    return stroke


def read_drawing(shape):
    """A Flash shape → a drawing: its fills, strokes and edges, as Flash has them."""
    drawing = {'fills': {}, 'strokes': {}, 'edges': []}
    for fill_xml in shape.iter(tag('FillStyle')):
        drawing['fills'][fill_xml.get('index')] = read_fill(fill_xml)
    for stroke_xml in shape.iter(tag('StrokeStyle')):
        drawing['strokes'][stroke_xml.get('index')] = read_stroke(stroke_xml)
    for edge in shape.iter(tag('Edge')):
        path = decimal_edges(edge.get('edges', '').strip())
        if path:
            fill_on_left = int(edge.get('fillStyle0', 0))
            fill_on_right = int(edge.get('fillStyle1', 0))
            stroke = int(edge.get('strokeStyle', 0))
            drawing['edges'].append([fill_on_left, fill_on_right, stroke, path])
    return drawing


def read_rectangle(rectangle):
    """A Flash rectangle object → an ordinary drawing: four edges (with
    rounded corners if it has them) around fill 1, outlined by stroke 1."""
    left, top = float(rectangle.get('x', 0)), float(rectangle.get('y', 0))
    right = left + float(rectangle.get('objectWidth', 0))
    bottom = top + float(rectangle.get('objectHeight', 0))
    half = min(right - left, bottom - top) / 2
    radius = {corner: min(float(rectangle.get(corner + 'RadiusAttr', rectangle.get(corner + 'Radius', 0))), half)
              for corner in ('topLeft', 'topRight', 'bottomRight', 'bottomLeft')}

    def twips(x, y):
        return f'{round(x * 20)} {round(y * 20)}'

    # Clockwise on screen: the inside is on the right of every edge.
    corners = [('topLeft', left, top, 1, 1), ('topRight', right, top, -1, 1),
               ('bottomRight', right, bottom, -1, -1), ('bottomLeft', left, bottom, 1, -1)]
    path = ''
    for i, (name, x, y, sx, sy) in enumerate(corners):
        r = radius[name]
        # Arrive along the side before this corner, leave along the next one.
        arrive = (x, y + sy * r) if i % 2 == 0 else (x + sx * r, y)
        leave = (x + sx * r, y) if i % 2 == 0 else (x, y + sy * r)
        path += (f'!{twips(*arrive)}' if i == 0 else f'|{twips(*arrive)}')
        if r:
            path += f'[{twips(x, y)} {twips(*leave)}'
    first = corners[0]
    path += f'|{twips(first[1], first[2] + first[4] * radius["topLeft"])}'

    fill = rectangle.find(tag('fill'))
    stroke = rectangle.find(tag('stroke'))
    drawing = {'fills': {}, 'strokes': {}, 'edges': []}
    if fill is not None and len(fill):
        drawing['fills']['1'] = read_fill(fill)
    if stroke is not None and len(stroke):
        drawing['strokes']['1'] = read_stroke(stroke)
    drawing['edges'].append([0, 1 if drawing['fills'] else 0, 1 if drawing['strokes'] else 0, path])
    return drawing


# ── brushes ─────────────────────────────────────────────────────────────────

SVG_NAMESPACE = '{http://www.w3.org/2000/svg}'
XLINK_HREF = '{http://www.w3.org/1999/xlink}href'

# Which way the artwork runs along the stroke. Animate stores a number; the
# order is Illustrator's. '3' is checked by eye against the show (S9E24,
# Chrysalis's mane); the others follow the same order but aren't checked yet.
ART_DIRECTIONS = {'0': 'left to right', '1': 'right to left', '2': 'top to bottom', '3': 'bottom to top'}


def read_brush_art(svg_text):
    """An art brush's SVG artwork → [(color, Flash edge string)], back to front,
    in pixels with the artwork's box starting at 0, 0. Animate writes plain
    filled paths (M, L, Q, Z), placed by <use> and matrix transforms."""
    svg = ET.fromstring(svg_text)
    by_id = {element.get('id'): element for element in svg.iter() if element.get('id')}
    shapes = []

    def walk(element, matrix):
        transform = element.get('transform', '')
        if transform.strip().startswith('matrix'):
            numbers = [float(v) for v in transform[transform.index('(') + 1:transform.index(')')].replace(',', ' ').split()]
            matrix = combine(matrix, tuple(numbers))
        if element.tag == SVG_NAMESPACE + 'defs':
            return                                   # drawn only where something <use>s it
        if element.tag == SVG_NAMESPACE + 'use':
            walk(by_id[element.get(XLINK_HREF).lstrip('#')], matrix)
            return
        if element.tag == SVG_NAMESPACE + 'path' and element.get('fill', 'none') != 'none':
            shapes.append((element.get('fill'), svg_path_to_edges(element.get('d', ''), matrix)))
        for child in element:
            walk(child, matrix)

    walk(svg, NO_TRANSFORM)
    return shapes


def svg_path_to_edges(d, matrix):
    """SVG path data (M, L, Q, Z, absolute) → a Flash edge string in twips."""
    tokens = d.replace(',', ' ')
    for command in 'MLQZ':
        tokens = tokens.replace(command, f' {command} ')
    tokens = tokens.split()

    def point(x, y):
        a, b, c, d_, tx, ty = matrix
        x, y = float(x), float(y)
        return f'{round((a * x + c * y + tx) * 20, 1):g} {round((b * x + d_ * y + ty) * 20, 1):g}'

    out, command, i, start, current = [], None, 0, None, None
    while i < len(tokens):
        if tokens[i] in 'MLQZ':
            command = tokens[i]
            i += 1
            if command == 'Z':
                if current != start:
                    out.append('|' + start)
                current = start
                continue
        if command == 'M':
            start = current = point(tokens[i], tokens[i + 1])
            out.append('!' + current)
            command = 'L'                            # numbers after a move are lines
            i += 2
        elif command == 'L':
            current = point(tokens[i], tokens[i + 1])
            out.append('|' + current)
            i += 2
        elif command == 'Q':
            current = point(tokens[i + 2], tokens[i + 3])
            out.append(f'[{point(tokens[i], tokens[i + 1])} {current}')
            i += 4
        else:
            raise ValueError(f'brush artwork uses SVG path command {tokens[i]!r}')
    return ''.join(out)


def read_text(text_xml):
    """A Flash text block → {kind, width, height, runs: [{text, font, size, color}]}.
    Carried as data, not drawn: in the show files it's production notes."""
    kind = text_xml.tag.replace(FLASH_NAMESPACE, '').replace('DOM', '').replace('Text', '').lower()
    text = {'kind': kind, 'runs': []}
    for name in ('width', 'height'):
        if text_xml.get(name) is not None:
            text[name] = float(text_xml.get(name))
    for run in text_xml.iter(tag('DOMTextRun')):
        characters = run.find(tag('characters'))
        attributes = run.find(tag('textAttrs') + '/' + tag('DOMTextAttrs'))
        entry = {'text': (characters.text or '').replace('\r', '\n') if characters is not None else ''}
        if attributes is not None:
            entry['font'] = attributes.get('face', '')
            entry['size'] = float(attributes.get('size', 12))
            entry['color'] = attributes.get('fillColor', '#000000')
        text['runs'].append(entry)
    return text


# ── symbols ─────────────────────────────────────────────────────────────────

def is_hidden(layers, layer):
    """Switched off with the eye in Flash's timeline, itself or a folder it's in."""
    while layer is not None:
        if layer.get('visible') == 'false':
            return True
        parent = layer.get('parentLayerIndex')
        layer = layers[int(parent)] if parent is not None else None
        if layer is not None and layer.get('layerType') != 'folder':
            return False                          # a mask's own eye doesn't hide what it masks
    return False


class Converter:
    def __init__(self, flash_symbols, notes=(), brush_definitions=None):
        self.flash_symbols = flash_symbols    # what the Flash file holds
        self.brush_definitions = brush_definitions or {}
        self.symbols = {}                     # what we write
        self.drawings = {}
        self.brushes = {}
        self.brush_ids = {}                   # Flash's brush index → our brush id
        self.notes = set(notes)               # things we couldn't carry over
        self.lengths = {}
        self.group_count = 0

    def length(self, name):
        """How many frames a symbol's timeline has."""
        if name not in self.lengths:
            longest = 1
            for flash_frame in self.flash_symbols[name].iter(tag('DOMFrame')):
                longest = max(longest, int(flash_frame.get('index', 0)) + int(flash_frame.get('duration', 1)))
            self.lengths[name] = longest
        return self.lengths[name]

    def add_drawing(self, shape):
        """Store a Flash shape's drawing once; identical drawings share one id."""
        drawing = read_drawing(shape)
        for stroke in drawing['strokes'].values():
            if 'brush_definition' in stroke:
                brush = self.brush(stroke.pop('brush_definition'))
                if brush:
                    # The stroke's own color is a placeholder: the brush's artwork is what shows.
                    stroke.pop('color', None)
                    stroke['brush'] = brush
                else:
                    stroke['kind'] = 'PaintBrushStroke'
        return self.store_drawing(drawing)

    def brush(self, index):
        """Flash's brush definition → our brush id (its artwork stored as drawings), or None."""
        if index not in self.brush_ids:
            self.brush_ids[index] = None
            definition = self.brush_definitions.get(index)
            if definition is None:
                self.notes.add(f'paint brush {index}: definition missing, drawn as a plain stroke')
            elif definition.get('FlashPaintBrushType') != 'ArtBrush':
                self.notes.add(f'{definition.get("FlashPaintBrushType")} paint brushes: not carried yet, drawn as plain strokes')
            else:
                svg = ET.fromstring(definition['svgData'])
                brush = {'art': [self.store_drawing({'fills': {'1': {'color': color}}, 'strokes': {},
                                                     'edges': [[1, 0, 0, edges]]})
                                 for color, edges in read_brush_art(definition['svgData'])],
                         'width': float(svg.get('width', '0').removesuffix('px')),
                         'height': float(svg.get('height', '0').removesuffix('px')),
                         'along': ART_DIRECTIONS.get(definition.get('artDirection'), 'left to right'),
                         'size': float(definition.get('diameter', 64))}
                if definition.get('artDirection') not in ART_DIRECTIONS:
                    self.notes.add(f'paint brush direction {definition.get("artDirection")!r}: read as left to right')
                fingerprint = hashlib.sha1(json.dumps(brush, sort_keys=True).encode()).hexdigest()[:10]
                self.brushes['b' + fingerprint] = brush
                self.brush_ids[index] = 'b' + fingerprint
        return self.brush_ids[index]

    def store_drawing(self, drawing):
        fingerprint = hashlib.sha1(json.dumps(drawing, sort_keys=True).encode()).hexdigest()[:10]
        drawing_id = 'd' + fingerprint
        self.drawings.setdefault(drawing_id, drawing)
        return drawing_id

    def convert(self, name):
        """Convert one symbol (and, along the way, every symbol it uses)."""
        if name in self.symbols:
            return
        self.symbols[name] = None                 # marks "in progress", so a loop can't recurse forever
        timeline = self.flash_symbols[name].find(tag('timeline')).find(tag('DOMTimeline'))
        layers = list(timeline.find(tag('layers')))
        length = self.length(name)

        # A key starts wherever any layer starts a new Flash frame. Frame labels
        # and comments ("a,e,i", "no top lashes", "Rotation") go on that key.
        key_starts, labels = {0}, {}
        for layer in layers:
            for flash_frame in layer.iter(tag('DOMFrame')):
                index = int(flash_frame.get('index', 0))
                key_starts.add(index)
                label = (flash_frame.get('name') or '').strip()
                if label and label not in labels.setdefault(index, []):
                    labels[index].append(label)
        key_starts = sorted(start for start in key_starts if start < length)

        keys = []
        previous_pieces = []
        for position, start in enumerate(key_starts):
            next_start = key_starts[position + 1] if position + 1 < len(key_starts) else length
            pieces = self.pieces_at(name, layers, start)
            self.assign_ids(pieces, previous_pieces)
            previous_pieces = pieces
            key = {'frame': start, 'duration': next_start - start}
            if labels.get(start):
                key['labels'] = labels[start]
            keys.append(dict(key, pieces=pieces))
        self.symbols[name] = {'length': length, 'keys': keys}

    def pieces_at(self, name, layers, frame):
        """Every piece showing at `frame`, back to front."""
        pieces = []
        # Flash lists the top layer first, so walk the layers backwards.
        for layer_number in reversed(range(len(layers))):
            layer = layers[layer_number]
            layer_kind = layer.get('layerType', 'normal')
            if layer_kind in ('guide', 'folder'):
                continue                          # never drawn
            flash_frame = frame_at(layer, frame)
            if flash_frame is None or flash_frame.find(tag('elements')) is None:
                continue                          # nothing on this layer at this frame
            tween, tweened_element = self.read_tween(name, layer, flash_frame)

            # Our key may start partway through Flash's frame.
            frames_already_played = frame - int(flash_frame.get('index', 0))

            masking = {}
            if is_hidden(layers, layer):
                masking['hidden'] = True
            if layer_kind == 'mask':
                masking['mask'] = f'm{layer_number}'
            parent = layer.get('parentLayerIndex')
            if parent is not None and layers[int(parent)].get('layerType') == 'mask':
                masking['clip'] = f'm{parent}'

            for element in flash_frame.find(tag('elements')):
                for piece in self.pieces_from(name, element, frames_already_played,
                                              NO_TRANSFORM, None, layer.get('name', '')):
                    piece.update(masking)
                    if element is tweened_element:
                        piece['tween'] = tween
                    pieces.append(piece)
        return pieces

    def read_tween(self, name, layer, flash_frame):
        """A tween starting at this Flash frame → (tween data, what it moves).

        Classic tweens move one instance toward its pose on the layer's next
        keyframe; shape tweens morph the layer's drawing (what it moves is
        then a new drawing, the start of the morph). Kept as data, not baked.
        """
        kind = flash_frame.get('tweenType')
        if not kind:
            return None, None
        where = f'{name.split("/")[-1]} (layer {layer.get("name")})'
        if kind not in ('motion', 'shape'):
            self.notes.add(f'{kind} tween in {where}: not carried yet')
            return None, None
        start, length = int(flash_frame.get('index', 0)), int(flash_frame.get('duration', 1))
        end_frame = frame_at(layer, start + length)
        if end_frame is not None and int(end_frame.get('index', 0)) != start + length:
            end_frame = None
        here = list(flash_frame.find(tag('elements')))
        there = list(end_frame.find(tag('elements'))) if end_frame is not None and \
            end_frame.find(tag('elements')) is not None else []
        if kind == 'shape':
            # Flash draws a shape tween's in-betweens from the morph it saved
            # with the frame, whatever the end key holds (MLP924_026: a mouth
            # interior whose end key is a symbol has an empty morph, so it
            # vanishes as the mouth closes).
            tween = {'frame': start, 'length': length}
            tween.update(read_ease(flash_frame))
            shape = self.read_morph(where, flash_frame, here, there, tween)
            return (tween, shape) if shape is not None else (None, None)
        if end_frame is None or not here or not there:
            return None, None                      # nowhere to go, nothing to move, or an empty end: Flash holds
        tween = {'frame': start, 'length': length, 'to': {}}
        tween.update(read_ease(flash_frame))

        # A classic tween moves exactly one symbol. Anything else (a drawing, a
        # group, several things, a symbol on one end only) is a broken tween,
        # and Flash holds the start. In the files seen so far these are mouth
        # charts with a leftover tween flag, where nothing moves anyway.
        if not (len(here) == len(there) == 1 and here[0].tag == there[0].tag == tag('DOMSymbolInstance')):
            if (len(here) == len(there) == 1 and here[0].tag == there[0].tag == tag('DOMGroup')
                    and read_matrix(here[0]) != read_matrix(there[0])):
                self.notes.add(f'motion tween of a moving group in {where}: held, not carried yet')
            return None, None
        # The end may show another symbol (a swap): Flash still moves the start
        # symbol toward the end pose, and the swap happens on the end key.
        a, b = here[0], there[0]
        tween['to']['matrix'] = [round(v, 5) for v in read_matrix(b)]
        if read_color_transform(b):
            tween['to']['color'] = read_color_transform(b)
        if pivot(b) != (0, 0):
            tween['to']['pivot'] = list(pivot(b))
        if pivot(a) != (0, 0):
            tween['pivot'] = list(pivot(a))
        if flash_frame.get('motionTweenRotate', 'auto') not in ('auto', 'none'):
            tween['rotate'] = flash_frame.get('motionTweenRotate')
            tween['turns'] = int(flash_frame.get('motionTweenRotateTimes', 0))
        return tween, a

    def read_morph(self, where, flash_frame, here, there, tween):
        """A shape tween → the start shape, with tween['morph'] = [a, b]: the
        morph Flash saved with the frame, as two drawings with the same edges
        in the same order (a at the start, b at the end).

        Flash's morph re-samples the curves, so it is close to the real
        drawings but not exact: renderers show the real drawing on the key
        and use the morph only in between, as Flash does."""
        morph = flash_frame.find(tag('MorphShape'))
        if not (len(here) == 1 and here[0].tag == tag('DOMShape')):
            return None                            # nothing to morph, or groups, symbols, several shapes: Flash holds
        if morph is None:
            if there:
                self.notes.add(f'shape tween in {where} without a saved morph: start shape held')
            return None
        start_shape = here[0]
        end_shapes = [e for e in there if e.tag == tag('DOMShape')]
        # The end key's colors, if it is a single shape; otherwise the start's.
        start_styles = read_drawing(start_shape)
        end_styles = read_drawing(end_shapes[0]) if len(there) == 1 and end_shapes else start_styles
        # The morph is in the layer's space; the piece draws in the shape's own.
        to_shape = invert(read_matrix(start_shape))
        a = {'fills': {}, 'strokes': {}, 'edges': []}
        b = {'fills': {}, 'strokes': {}, 'edges': []}
        style_keys = {}
        for segment in morph.iter(tag('MorphSegment')):
            # A segment with a fill outlines an area; one without draws its stroke.
            kind = 'fills' if segment.get('fillIndex1') is not None else 'strokes'
            index_name = 'fillIndex' if kind == 'fills' else 'strokeIndex'
            pair = (kind, segment.get(index_name + '1', '0'), segment.get(index_name + '2', '0'))
            if pair not in style_keys:
                key = str(sum(1 for k in style_keys if k[0] == kind) + 1)
                style_keys[pair] = key
                # Flash counts these from 0; drawings count styles from 1.
                a[kind][key] = start_styles[kind].get(str(int(pair[1]) + 1), {'color': '#000000'})
                b[kind][key] = end_styles[kind].get(str(int(pair[2]) + 1), {'color': '#000000'})
            key = int(style_keys[pair])
            for drawing, side in ((a, 'A'), (b, 'B')):
                def point(xml, name):
                    # XFL leaves out values that are the default: a missing point is 0, 0.
                    return twips_text(to_shape, morph_point(xml.get(name + side, '0, 0')))
                path = '!%s %s' % point(segment, 'startPoint')
                for curve in segment.findall(tag('MorphCurves')):
                    if curve.get('isLine') == 'true':
                        path += '|%s %s' % point(curve, 'anchorPoint')
                    else:
                        path += '[%s %s %s %s' % (point(curve, 'controlPoint') + point(curve, 'anchorPoint'))
                drawing['edges'].append([key, 0, 0, path] if kind == 'fills' else [0, 0, key, path])
        tween['morph'] = [self.store_drawing(a), self.store_drawing(b)]
        return start_shape

    def pieces_from(self, owner, element, frames_already_played, outer_matrix, group, layer_name):
        """One Flash element → its pieces (a shape or instance gives one, a group several)."""
        if element.tag == tag('DOMShape'):
            piece = {'drawing': self.add_drawing(element), '_name': layer_name or 'drawing'}
            return [self.finish(piece, combine(outer_matrix, read_matrix(element)), group)]

        if element.tag == tag('DOMGroup'):
            group_matrix = read_matrix(element)
            if not group:
                self.group_count += 1
                group = f'g{self.group_count}'
            pieces = []
            for member in element.find(tag('members')):
                if member.tag == tag('DOMShape') and read_matrix(member) == group_matrix:
                    # Flash repeats the group's matrix on shapes inside it; applying
                    # both would move them twice (rule found in FLA-RE).
                    piece = {'drawing': self.add_drawing(member), '_name': layer_name or 'drawing'}
                    pieces.append(self.finish(piece, combine(outer_matrix, group_matrix), group))
                else:
                    pieces += self.pieces_from(owner, member, frames_already_played,
                                               combine(outer_matrix, group_matrix), group, layer_name)
            return pieces

        if element.tag == tag('DOMSymbolInstance'):
            child = element.get('libraryItemName')
            if child not in self.flash_symbols or child == owner:
                self.notes.add(f'missing symbol {child!r}')
                return []
            self.convert(child)
            loop = element.get('loop', 'loop')
            first_frame = int(element.get('firstFrame', 0))
            start = self.advance(first_frame, frames_already_played, loop, self.length(child))
            piece = {'symbol': child, 'start': start, 'loop': loop, '_name': child.split('/')[-1]}
            color = read_color_transform(element)
            if color:
                piece['color'] = color
            return [self.finish(piece, combine(outer_matrix, read_matrix(element)), group)]

        if element.tag == tag('DOMRectangleObject'):
            piece = {'drawing': self.store_drawing(read_rectangle(element)), '_name': layer_name or 'rectangle'}
            return [self.finish(piece, combine(outer_matrix, read_matrix(element)), group)]

        if element.tag in (tag('DOMStaticText'), tag('DOMDynamicText'), tag('DOMInputText')):
            piece = {'text': read_text(element), '_name': 'text'}
            return [self.finish(piece, combine(outer_matrix, read_matrix(element)), group)]

        self.notes.add(f'{element.tag.replace(FLASH_NAMESPACE, "")}: not carried yet')
        return []

    @staticmethod
    def advance(first_frame, frames_played, loop, length):
        """Which frame of a symbol shows after `frames_played`, by Flash's rules."""
        if loop == 'single frame':
            return first_frame
        if loop == 'play once':
            return min(first_frame + frames_played, length - 1)
        return (first_frame + frames_played) % length       # 'loop': wrap around

    @staticmethod
    def finish(piece, matrix, group):
        if matrix != NO_TRANSFORM:
            piece['matrix'] = [round(number, 5) for number in matrix]
        if group:
            piece['group'] = group
        return piece

    @staticmethod
    def assign_ids(pieces, previous_pieces):
        """The same thing showing in the previous key is the same piece (same id)."""
        shows = lambda piece: piece.get('symbol') or piece.get('drawing')
        ids_to_reuse = {}
        for old in previous_pieces:
            ids_to_reuse.setdefault(shows(old), []).append(old['id'])
        ids_seen_before = {old['id'] for old in previous_pieces}
        ids_given = set()
        for piece in pieces:
            name = piece.pop('_name')
            reusable = ids_to_reuse.get(shows(piece))
            if reusable:
                piece['id'] = reusable.pop(0)
            else:
                new_id, number = name, 2
                while new_id in ids_seen_before or new_id in ids_given:
                    new_id, number = f'{name}_{number}', number + 1
                piece['id'] = new_id
            ids_given.add(piece['id'])
            # Put the id first in the file, so a piece reads "id, then what it is".
            for key in [key for key in piece if key != 'id']:
                piece[key] = piece.pop(key)


def main(arguments):
    if len(arguments) != 3:
        sys.exit(__doc__)
    flash_file, symbol_name, output = arguments
    flash_symbols, reading_notes, brush_definitions = open_flash_file(flash_file)
    symbol_name = find_symbol(flash_symbols, symbol_name)
    converter = Converter(flash_symbols, reading_notes, brush_definitions)
    converter.convert(symbol_name)
    document = {'flank': 0,
                'source': {'file': Path(flash_file).name, 'symbol': symbol_name},
                'root': symbol_name,
                'symbols': converter.symbols,
                'drawings': converter.drawings,
                **({'brushes': converter.brushes} if converter.brushes else {}),
                'notes': sorted(converter.notes)}
    files = write_folder(document, output)
    placements = sum(len(key['pieces']) for symbol in converter.symbols.values() for key in symbol['keys'])
    print(f'{symbol_name}: {len(converter.symbols)} symbols, {len(converter.drawings)} drawings, '
          f'{placements} piece placements → {output}/ ({files} files)')
    for note in sorted(converter.notes):
        print('  note:', note)


if __name__ == '__main__':
    main(sys.argv[1:])
